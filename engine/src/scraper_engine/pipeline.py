"""Pipeline: fetch -> extract -> normalize -> pós-processamento -> validação do schema."""

from __future__ import annotations

import logging
import math
from collections.abc import Callable, Hashable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from types import MappingProxyType
from typing import Any
from urllib.parse import unquote, urlsplit

from scraper_engine.busca import AVISO_ORCAMENTO, BuscaMontada, orcamento_apertado
from scraper_engine.errors import ExtractionError, NormalizationError, SpecError
from scraper_engine.extract.rsc_json import RscExtraction, extract_rsc_json
from scraper_engine.fetch.base import Fetcher, FetchResult
from scraper_engine.fetch.classificacao import OK, Classificacao, Kind, classifica
from scraper_engine.fetch.guard import (
    DisjuntorAberto,
    DominioEmPausa,
    Guard,
    OrcamentoEsgotado,
    RobotsIndisponivel,
    RobotsProibe,
)
from scraper_engine.normalize import NORMALIZERS, apply_chain, map_attributes
from scraper_engine.paths import get_path
from scraper_engine.postprocess import ContextoPos, Descartar, PosProcessador
from scraper_engine.result import BuscaResult, PageResult, Pulado, RunResult, StopReason
from scraper_engine.spec.models import SourceSpec
from scraper_engine.spec.vertical import VerticalSpec, erros_do_item

log = logging.getLogger("scraper_engine.pipeline")

Clock = Callable[[], datetime]

#: Chaves que fecham o item, nesta ordem, depois de todos os outros campos.
_CHAVES_FINAIS = ("atributos", "coletado_em")


def _soma(destino: dict[str, int], chave: str, n: int = 1) -> None:
    destino[chave] = destino.get(chave, 0) + n


def _iso_utc(momento: datetime) -> str:
    if momento.tzinfo is not None:
        momento = momento.astimezone(UTC)
    return momento.strftime("%Y-%m-%dT%H:%M:%SZ")


def _nome(funcao: Any) -> str:
    return str(getattr(funcao, "__qualname__", None) or repr(funcao))


#: Aviso de página cujos ids já tinham sido todos vistos na mesma busca (D82).
AVISO_PAGINACAO_IGNORADA = "pagination_ignored"
#: Aviso de duas buscas da run com o mesmo conjunto de ids (D82).
AVISO_CONJUNTO_IDENTICO = "identical_result_set"
#: Aviso de ids repetidos entre buscas ou na mesma posição entre páginas (D89).
AVISO_ITENS_UBIQUOS = "itens_ubiquos"
#: Aviso de página servida com índice diferente do pedido (D91).
AVISO_PAGINA_DIFERENTE = "pagina_diferente_da_pedida"


def _segmentos(url: str) -> list[str]:
    """Segmentos não vazios do caminho da URL (sem consulta nem fragmento), decodificados."""
    return [s for s in unquote(urlsplit(url).path).split("/") if s]


def canonico_coerente(pedida: str, canonico: str) -> bool:
    """Se o caminho canônico é coerente com o pedido (D90).

    Os caminhos são comparados por segmentos, sem host, consulta, fragmento nem barras
    sobrando, depois de decodificar ``%xx``: o caminho pedido tem de ser um prefixo do
    canônico (igual a ele ou com segmentos a mais no canônico). Canônico mais curto que o
    pedido (por exemplo, uma busca mais ampla servida no lugar da pedida) ou com outro
    segmento é incoerente.
    """
    pedidos = _segmentos(pedida)
    return _segmentos(canonico)[: len(pedidos)] == pedidos


@dataclass
class _Pagina:
    """Desfecho de uma página dentro da run (uso interno do ``Pipeline``)."""

    ok: bool
    #: A run inteira deve parar (disjuntor, orçamento, pausa, robots indisponível).
    interrompe: bool
    pagina: PageResult | None = None
    extracao: RscExtraction | None = None
    #: Identidades dos itens da página (antes da deduplicação e dos pós-processadores).
    ids: list[Hashable] = field(default_factory=list)
    #: Posição (índice entre os itens que passaram pelo extrator) -> identidade (D89).
    posicoes: dict[int, Hashable] = field(default_factory=dict)
    #: O índice da página servida difere do pedido (D91): a busca para sem aproveitá-la.
    diferente: bool = False


class Pipeline:
    """Busca as URLs, extrai os itens brutos e os normaliza conforme a spec.

    Com ``guard``, as URLs http(s) passam por ele (S5a); as demais (``file://``, ou todas
    sem ``guard``) vão direto ao ``fetcher`` e só passam pela classificação de conteúdo
    (D68). Toda página recebe um veredito (``PageResult.tipo``): array ausente é
    ``payload_missing``; vazio sem total 0 ou razão de válidos abaixo de
    ``expect.min_valid_ratio`` é ``layout_broken`` (neste caso os itens válidos ficam).

    Depois da normalização, cada item passa pelos ``posprocessadores`` em ordem; eles
    recebem o item ainda sem ``coletado_em`` e um ``ContextoPos`` (com ``params``). Um
    ``Descartar(motivo)`` tira o item e conta ``pos:<motivo>`` em
    ``descartados_por_motivo``; qualquer outra exceção (ou retorno que não seja ``dict``)
    também tira o item, conta ``pos_erro:<NomeDaExcecao>`` e registra em ``erros``, sem
    derrubar a run. Com ``vertical``, cada item final é validado contra o schema e os
    problemas viram contagens em ``erros_schema``; o item nunca é descartado por isso.

    Ordem das chaves de cada item: ``fonte``, ``vertical``, os campos de ``fields`` na
    ordem da spec, os campos novos dos pós-processadores na ordem em que foram inseridos,
    ``atributos`` (se houver) e, por último, ``coletado_em`` (do relógio injetado).

    Identidade (D82): com ``spec.identity``, o valor desse campo (já normalizado, antes dos
    pós-processadores) identifica o item na run; repetido é descartado e contado em
    ``duplicados``. Item com identidade nula não é deduplicado.

    Duas formas de rodar: ``run(urls)`` (lista de URLs, sem paginação, D54/D74) e
    ``run_buscas(buscas)`` (buscas do bloco ``search`` com paginação, D80/D81). Com
    ``debug_html``, o corpo de cada página buscada é gravado nessa pasta (D84).
    """

    def __init__(
        self,
        spec: SourceSpec,
        fetcher: Fetcher,
        clock: Clock,
        *,
        posprocessadores: Sequence[PosProcessador] = (),
        vertical: VerticalSpec | None = None,
        params: Mapping[str, Any] | None = None,
        guard: Guard | None = None,
        debug_html: Path | None = None,
    ) -> None:
        self.spec = spec
        self.debug_html = debug_html
        self._vistos: set[Hashable] = set()
        self._n_debug = 0
        self.fetcher = fetcher
        #: Com ``guard``, URLs http(s) passam por ele; ``file://`` e as demais usam ``fetcher``.
        self.guard = guard
        self.clock = clock
        self.posprocessadores: tuple[PosProcessador, ...] = tuple(posprocessadores)
        self.vertical = vertical
        # Cópia somente leitura: um pós-processador não altera os params dos demais.
        self.contexto = ContextoPos(
            params=MappingProxyType(dict(params or {})),
            fonte=spec.source,
            vertical=spec.vertical,
        )
        self._valida_normalizadores()
        if vertical is not None and vertical.vertical != spec.vertical:
            raise SpecError(
                f"a spec da fonte {spec.source!r} é da vertical {spec.vertical!r}, "
                f"mas o schema passado é da vertical {vertical.vertical!r}"
            )

    def _valida_normalizadores(self) -> None:
        usados: list[str] = [n for f in self.spec.fields.values() for n in f.parse]
        if self.spec.attributes:
            usados += [n for m in self.spec.attributes.map.values() for n in m.parse]
        desconhecidos = sorted({n for n in usados if n not in NORMALIZERS})
        if desconhecidos:
            raise SpecError(f"normalizadores desconhecidos na spec: {', '.join(desconhecidos)}")

    def _normaliza(self, bruto: dict[str, Any], res: RunResult) -> dict[str, Any]:
        item: dict[str, Any] = {"fonte": self.spec.source, "vertical": self.spec.vertical}
        for nome, campo in self.spec.fields.items():
            try:
                item[nome] = apply_chain(get_path(bruto, campo.path), campo.parse)
            except (NormalizationError, ValueError, TypeError):
                item[nome] = None
                _soma(res.erros_normalizacao, nome)
        if self.spec.attributes:
            item["atributos"] = map_attributes(
                bruto,
                self.spec.attributes,
                on_error=lambda c: _soma(res.erros_normalizacao, c),
                on_enum_default=lambda c: _soma(res.enum_default_por_campo, c),
            )
        return item

    def _pos_processa(
        self, item: dict[str, Any], res: RunResult, url: str
    ) -> dict[str, Any] | None:
        """Aplica os pós-processadores em ordem; ``None`` se o item foi descartado."""
        for pos in self.posprocessadores:
            try:
                novo = pos(item, self.contexto)
                if not isinstance(novo, dict):
                    raise TypeError(
                        f"pós-processador devolveu {type(novo).__name__}, esperado dict"
                    )
            except Descartar as d:
                _soma(res.descartados_por_motivo, f"pos:{d.motivo}")
                return None
            except Exception as exc:
                tipo = type(exc).__name__
                _soma(res.descartados_por_motivo, f"pos_erro:{tipo}")
                res.erros.append(f"{url}: pós-processador {_nome(pos)}: {tipo}: {exc}")
                log.warning("pós-processador %s falhou em %s: %r", _nome(pos), url, exc)
                return None
            item = novo
        return item

    def _ordena(self, item: dict[str, Any], coletado_em: str) -> dict[str, Any]:
        """Reordena as chaves de forma determinística e fecha com ``coletado_em``."""
        saida = {k: item[k] for k in ("fonte", "vertical", *self.spec.fields) if k in item}
        for chave, valor in item.items():
            if chave not in saida and chave not in _CHAVES_FINAIS:
                saida[chave] = valor
        if "atributos" in item:
            saida["atributos"] = item["atributos"]
        saida["coletado_em"] = coletado_em
        return saida

    def _identidade(self, item: dict[str, Any]) -> Hashable | None:
        """Valor de ``spec.identity`` no item; nulo sem ``identity`` ou valor não escalar."""
        if self.spec.identity is None:
            return None
        valor = item.get(self.spec.identity)
        if isinstance(valor, (str, int, float, bool)):
            return valor
        return None

    def _processa(
        self,
        bruto: dict[str, Any],
        res: RunResult,
        url: str,
        coletado_em: str,
        pagina: PageResult,
        ids: list[Hashable],
        posicoes: dict[int, Hashable],
        posicao: int,
    ) -> dict[str, Any] | None:
        normalizado = self._normaliza(bruto, res)
        chave = self._identidade(normalizado)
        if chave is not None:
            ids.append(chave)
            posicoes[posicao] = chave
            if chave in self._vistos:
                res.duplicados += 1
                pagina.duplicados += 1
                return None
            self._vistos.add(chave)
        item = self._pos_processa(normalizado, res, url)
        if item is None:
            return None
        item = self._ordena(item, coletado_em)
        if self.vertical is not None:
            for erro in erros_do_item(self.vertical, item):
                _soma(res.erros_schema, erro)
        return item

    # ------------------------------------------------------------ veredito de conteúdo

    def _avalia_conteudo(
        self,
        resp: FetchResult,
        caixa: dict[str, Any],
        pagina_n: int | None = None,
        *,
        url: str | None = None,
        indice_pedido: int | None = None,
    ) -> Classificacao:
        """Extrai e julga a página (S2, seção 6; D65 ``expect``); guarda a extração em ``caixa``.

        Array ausente vira ``payload_missing``. Com ``extract.canonical_key`` e ``url``
        http(s), canônico incoerente com o caminho pedido vira ``unexpected_redirect`` e a
        página nunca vira resultado (D90, ``canonico_coerente``). Com
        ``extract.page_index_key`` e ``indice_pedido``, índice servido diferente do pedido
        marca ``caixa["pagina_diferente"]`` e a página não é aproveitada, sem erro (D91).
        Vazio sem total 0 declarado ou razão de válidos abaixo de ``min_valid_ratio`` vira
        ``layout_broken`` (D66); os excluídos por ``exclude`` não contam em nenhum dos dois
        (D87). Na paginação, a página ``n >= 2`` vazia com ``(n - 1) * page_size >= total``
        (ambos declarados na própria página) é fim legítimo dos resultados (S2, seção 6,
        ``end_of_results``).
        """
        ext, exp = self.spec.extract, self.spec.expect
        caixa.clear()
        try:
            e = extract_rsc_json(
                resp.text,
                ext.items_key,
                ext.require,
                ext.total_key,
                ext.page_size_key,
                exclude=ext.exclude,
                canonical_key=ext.canonical_key,
                page_index_key=ext.page_index_key,
                expansion_key=ext.expansion_key,
            )
        except ExtractionError as exc:
            return Classificacao(Kind.PAYLOAD_MISSING, motivo=f"extração: {exc}")
        if (
            ext.canonical_key
            and url is not None
            and urlsplit(url).scheme.lower()
            in (
                "http",
                "https",
            )
        ):
            if not e.canonico:
                log.warning(
                    "%s: canonical_key %r ausente no payload; página não conferida",
                    url,
                    ext.canonical_key,
                )
            elif not canonico_coerente(url, e.canonico):
                return Classificacao(
                    Kind.UNEXPECTED_REDIRECT,
                    motivo=f"página servida com canônico {e.canonico} diferente do pedido",
                )
        if ext.page_index_key and indice_pedido is not None:
            if e.indice_pagina is None:
                log.warning(
                    "%s: page_index_key %r ausente no payload; índice não conferido",
                    url,
                    ext.page_index_key,
                )
            elif e.indice_pagina != indice_pedido:
                caixa["pagina_diferente"] = (indice_pedido, e.indice_pagina)
                return OK
        caixa["extracao"] = e
        if e.considerados == 0:
            if e.total == 0:
                return OK
            if (
                pagina_n is not None
                and pagina_n >= 2
                and e.total is not None
                and e.page_size
                and (pagina_n - 1) * e.page_size >= e.total
            ):
                return OK
            declarado = "sem total declarado" if e.total is None else f"total declarado {e.total}"
            return Classificacao(Kind.LAYOUT_BROKEN, motivo=f"página vazia {declarado}")
        razao = len(e.itens) / e.considerados
        if razao < exp.min_valid_ratio:
            caixa["manter_itens"] = True
            return Classificacao(
                Kind.LAYOUT_BROKEN,
                motivo=(
                    f"{len(e.itens)} de {e.considerados} itens válidos ({razao:.2f}), "
                    f"abaixo de min_valid_ratio ({exp.min_valid_ratio:g})"
                ),
            )
        return OK

    def _registra_avisos(self, e: RscExtraction, res: RunResult, url: str) -> None:
        minimo = self.spec.expect.min_items
        if minimo is None or len(e.itens) >= minimo:
            return
        if e.total is not None and e.total < minimo:
            return
        _soma(res.avisos, "below_min")
        log.warning(
            "página com %d itens válidos, abaixo de min_items (%d): %s", len(e.itens), minimo, url
        )

    def _consome(
        self,
        e: RscExtraction,
        res: RunResult,
        pagina: PageResult,
        url: str,
        coletado_em: str,
        ids: list[Hashable],
        posicoes: dict[int, Hashable],
    ) -> None:
        pagina.itens_brutos = e.itens_brutos
        res.itens_brutos += e.itens_brutos
        for motivo, n in e.descartados.items():
            _soma(res.descartados_por_motivo, motivo, n)
        if res.total_anunciado is None:
            res.total_anunciado = e.total
        if res.page_size is None:
            res.page_size = e.page_size
        processados = (
            self._processa(b, res, url, coletado_em, pagina, ids, posicoes, n)
            for n, b in enumerate(e.itens)
        )
        novos = [item for item in processados if item is not None]
        pagina.itens = len(novos)
        res.itens.extend(novos)

    # ------------------------------------------------------------ busca

    def _usa_guard(self, url: str) -> bool:
        return self.guard is not None and urlsplit(url).scheme.lower() in ("http", "https")

    async def _busca_direta(
        self,
        url: str,
        caixa: dict[str, Any],
        pagina_n: int | None = None,
        indice_pedido: int | None = None,
    ) -> tuple[FetchResult, Classificacao]:
        """Sem ``Guard`` (``file://`` e fetchers injetados): só classificação de conteúdo (D68)."""
        resp = await self.fetcher.fetch(url)
        cl = classifica(resp, self.spec.fetch.guards, 0.0, transporte=False)
        if cl.ok:
            cl = self._avalia_conteudo(resp, caixa, pagina_n, url=url, indice_pedido=indice_pedido)
        return resp, cl

    def _para(
        self, res: RunResult, motivo: StopReason, erro: str, pulado: Pulado | None = None
    ) -> None:
        res.stop_reason = motivo
        res.erros.append(erro)
        if pulado is not None and not res.paginas:
            res.pulado = pulado
        log.warning("run interrompida (%s): %s", motivo, erro)

    def _grava_debug(self, url: str, resp: FetchResult) -> None:
        """Grava o corpo da página em ``debug_html`` (D84); falha de escrita só vai ao log."""
        if self.debug_html is None:
            return
        self._n_debug += 1
        destino = self.debug_html / f"pagina-{self._n_debug:03d}.html"
        try:
            destino.write_bytes(resp.body)
        except OSError as exc:
            log.warning("--debug-html: não foi possível gravar %s: %s", destino, exc)
            return
        log.info("--debug-html: %s gravada em %s", url, destino)

    def _inicia(self, urls: Sequence[str]) -> tuple[RunResult, str]:
        self._vistos = set()
        self._n_debug = 0
        guard = self.guard
        if guard is not None:
            guard.iniciar_run()
            if self.spec.robots_policy == "ignore" and any(self._usa_guard(u) for u in urls):
                log.info("robots_policy ignore: o robots.txt não é buscado nem respeitado (M14)")
        return RunResult(robots_policy=self.spec.robots_policy), _iso_utc(self.clock())

    def _encerra(self, res: RunResult) -> RunResult:
        if self.guard is not None:
            res.requisicoes = list(self.guard.requisicoes)
            res.disjuntor, res.espacamento, res.orcamento = self.guard.instantaneo()
            res.estado_saude = self.guard.store.estado_saude
        return res

    async def _pagina(
        self,
        url: str,
        res: RunResult,
        coletado_em: str,
        pagina_n: int | None = None,
        indice_pedido: int | None = None,
    ) -> _Pagina:
        """Busca, julga e consome uma página. ``pagina_n`` e ``indice_pedido`` (valor do
        parâmetro de página, D91) só na paginação (``run_buscas``)."""
        caixa: dict[str, Any] = {}
        parada: StopReason | None = None
        guard = self.guard
        if guard is not None and self._usa_guard(url):
            avaliar = partial(
                self._avalia_conteudo,
                caixa=caixa,
                pagina_n=pagina_n,
                url=url,
                indice_pedido=indice_pedido,
            )
            try:
                busca = await guard.buscar(url, avaliar)
            except DisjuntorAberto as exc:
                self._para(res, "breaker", f"{url}: {exc}", "skipped_breaker")
                return _Pagina(ok=False, interrompe=True)
            except OrcamentoEsgotado as exc:
                pulado: Pulado | None = "skipped_budget" if exc.motivo == "hora" else None
                self._para(res, "budget", f"{url}: {exc}", pulado)
                return _Pagina(ok=False, interrompe=True)
            except (DominioEmPausa, RobotsIndisponivel) as exc:
                self._para(res, "error", f"{url}: {exc}")
                return _Pagina(ok=False, interrompe=True)
            except RobotsProibe as exc:
                proibida = PageResult(url=url, status=None, erro=str(exc))
                res.paginas.append(proibida)
                res.erros.append(f"{url}: {exc}")
                log.warning("%s", exc)
                return _Pagina(ok=False, interrompe=False, pagina=proibida)
            resp, cl, parada = busca.resp, busca.classificacao, busca.parada
        else:
            resp, cl = await self._busca_direta(url, caixa, pagina_n, indice_pedido)
        if resp is not None:
            self._grava_debug(url, resp)
        pagina = PageResult(
            url=url, status=resp.status if resp is not None else None, tipo=cl.kind.value
        )
        res.paginas.append(pagina)
        extracao: RscExtraction | None = caixa.get("extracao")
        ids: list[Hashable] = []
        posicoes: dict[int, Hashable] = {}
        diferente = caixa.get("pagina_diferente")
        if diferente is not None:
            _soma(res.avisos, AVISO_PAGINA_DIFERENTE)
            log.warning(
                "página %d pedida, %d servida: busca encerrada sem aproveitar %s",
                diferente[0],
                diferente[1],
                url,
            )
        if extracao is not None:
            self._registra_avisos(extracao, res, url)
        if extracao is not None and (cl.ok or caixa.get("manter_itens")):
            self._consome(extracao, res, pagina, url, coletado_em, ids, posicoes)
        if not cl.ok:
            pagina.erro = cl.motivo or cl.kind.value
            res.erros.append(f"{url}: {pagina.erro}")
            log.warning("página com falha (%s): %s: %s", cl.kind.value, url, pagina.erro)
        else:
            log.info("página ok: %s (%d itens)", url, pagina.itens)
        if parada is not None:
            res.stop_reason = parada
        return _Pagina(
            ok=cl.ok,
            interrompe=parada is not None,
            pagina=pagina,
            extracao=extracao,
            ids=ids,
            posicoes=posicoes,
            diferente=diferente is not None,
        )

    async def run(self, urls: str | Sequence[str]) -> RunResult:
        """Processa as URLs em ordem, sem paginação. Falha de página vira erro explícito.

        Uma página com falha não impede as seguintes; a run para (``stop_reason``) quando o
        disjuntor ou o orçamento não deixam buscar, quando o domínio pede pausa longa e
        quando o robots.txt está indisponível em ``strict`` (D66, D67, D71, D74).
        """
        lista = [urls] if isinstance(urls, str) else list(urls)
        res, coletado_em = self._inicia(lista)
        for url in lista:
            if (await self._pagina(url, res, coletado_em)).interrompe:
                break
        return self._encerra(res)

    async def run_buscas(
        self, buscas: Sequence[BuscaMontada], max_pages: int | None = None
    ) -> RunResult:
        """Roda as buscas em ordem, cada uma com suas páginas (D80, D81, D82).

        Numa busca, a página ``n`` só é pedida depois do veredito da ``n - 1``. A busca para:
        na falha de uma página (``stop_reason`` ``error``; as outras buscas seguem); na
        página vazia; na última página pelo total (``ceil(total / page_size)``, lidos da
        1ª página da busca); quando todos os ids da página ``n >= 2`` já tinham sido vistos
        na busca (aviso ``pagination_ignored``); ou em ``max_pages`` (``stop_reason``
        ``max_pages``). Disjuntor, orçamento, pausa longa e robots indisponível param a run
        inteira, como em ``run``. Duas buscas com o mesmo conjunto (não vazio) de ids geram
        o aviso ``identical_result_set``. Se ``buscas x max_pages`` passa de 75% de
        ``max_requests_per_run``, o aviso ``budget_over_75pct`` é registrado no início.
        Com ``extract.page_index_key``, a página servida com índice diferente do pedido
        encerra a busca sem ser aproveitada, com o aviso ``pagina_diferente_da_pedida`` (D91).
        Com ``extract.expansion_key``, a página com a marca de expansão é aproveitada e é a
        última da busca (D121 item 3).

        Ao fim, ``_ubiquos`` procura ids repetidos entre buscas ou na mesma posição em
        páginas da mesma busca (D89): o aviso ``itens_ubiquos`` conta os ids, listados em
        ``RunResult.itens_ubiquos``; nada é descartado.

        O ``stop_reason`` da run é o da interrupção, se houve; senão ``error`` se alguma
        busca parou por falha; senão ``max_pages`` se alguma parou no teto; senão
        ``completed``. Cada busca tem o seu em ``RunResult.buscas``.
        """
        teto = max_pages
        if teto is None:
            teto = self.spec.pagination.max_pages if self.spec.pagination is not None else 1
        if teto < 1:
            raise ValueError("max_pages deve ser >= 1")
        res, coletado_em = self._inicia([b.url for b in buscas])
        if orcamento_apertado(self.spec, len(buscas), teto):
            _soma(res.avisos, AVISO_ORCAMENTO)
            log.warning(
                "%d busca(s) x %d página(s) passa de 75%% de max_requests_per_run (%d)",
                len(buscas),
                teto,
                self.spec.fetch.rate_limit.max_requests_per_run,
            )
        conjuntos: list[tuple[str, frozenset[Hashable]]] = []
        posicoes_por_busca: list[list[dict[int, Hashable]]] = []
        interrompida = False
        for busca in buscas:
            rb = BuscaResult(url=busca.url)
            res.buscas.append(rb)
            ids_busca: set[Hashable] = set()
            posicoes: list[dict[int, Hashable]] = []
            posicoes_por_busca.append(posicoes)
            interrompida = await self._pagina_busca(
                busca, rb, res, coletado_em, ids_busca, teto, posicoes
            )
            if ids_busca:
                iguais = [u for u, c in conjuntos if c == ids_busca]
                if iguais:
                    _soma(res.avisos, AVISO_CONJUNTO_IDENTICO)
                    log.warning("busca %s com o mesmo conjunto de ids de %s", busca.url, iguais[0])
                conjuntos.append((busca.url, frozenset(ids_busca)))
            if interrompida:
                break
        self._ubiquos(res, [c for _, c in conjuntos], posicoes_por_busca)
        if not interrompida:
            motivos = {b.stop_reason for b in res.buscas}
            if "error" in motivos:
                res.stop_reason = "error"
            elif "max_pages" in motivos:
                res.stop_reason = "max_pages"
        return self._encerra(res)

    def _ubiquos(
        self,
        res: RunResult,
        conjuntos: Sequence[frozenset[Hashable]],
        posicoes_por_busca: Sequence[Sequence[Mapping[int, Hashable]]],
    ) -> None:
        """Detector de itens ubíquos (D89), só aviso.

        Um id é ubíquo se está em 2 ou mais buscas da run, ou na mesma posição em 2 ou mais
        páginas da mesma busca. Só contam os itens que passaram pelo extrator (``require`` e
        ``exclude``, camada 1) e as páginas aproveitadas pela busca. Buscas com o mesmo
        conjunto de ids (já avisadas por ``identical_result_set``) contam como uma só, e a
        página que encerrou a busca por ``pagination_ignored`` não entra.
        """
        achados: dict[Hashable, None] = {}
        em_buscas: dict[Hashable, int] = {}
        for conjunto in dict.fromkeys(conjuntos):
            for i in conjunto:
                em_buscas[i] = em_buscas.get(i, 0) + 1
        for paginas in posicoes_por_busca:
            vistos: dict[tuple[int, Hashable], int] = {}
            for pagina in paginas:
                for par in pagina.items():
                    vistos[par] = vistos.get(par, 0) + 1
                    if vistos[par] == 2:
                        achados[par[1]] = None
            for pagina in paginas:
                for i in pagina.values():
                    if em_buscas.get(i, 0) >= 2:
                        achados[i] = None
        if not achados:
            return
        res.itens_ubiquos = list(achados)
        _soma(res.avisos, AVISO_ITENS_UBIQUOS, len(achados))
        log.warning(
            "%d id(s) repetido(s) entre buscas ou na mesma posição entre páginas: %s",
            len(achados),
            res.itens_ubiquos,
        )

    async def _pagina_busca(
        self,
        busca: BuscaMontada,
        rb: BuscaResult,
        res: RunResult,
        coletado_em: str,
        ids_busca: set[Hashable],
        teto: int,
        posicoes: list[dict[int, Hashable]],
    ) -> bool:
        """Pagina uma busca; devolve se a run inteira foi interrompida. Guarda em
        ``posicoes`` as posições dos ids de cada página aproveitada (D89)."""
        ultima: int | None = None
        n = 0
        while True:
            n += 1
            url = busca.url_da_pagina(n)
            pedido = busca.pagination.start + n - 1 if busca.pagination is not None else None
            p = await self._pagina(url, res, coletado_em, pagina_n=n, indice_pedido=pedido)
            if p.pagina is not None:
                rb.paginas += 1
                rb.itens += p.pagina.itens
                rb.duplicados += p.pagina.duplicados
            if p.interrompe:
                rb.stop_reason = res.stop_reason
                return True
            if not p.ok:
                rb.stop_reason = "error"
                log.warning("busca encerrada pela falha da página %d: %s", n, url)
                return False
            e = p.extracao
            if p.diferente or e is None or e.considerados == 0:
                return False
            if n >= 2 and p.ids and all(i in ids_busca for i in p.ids):
                _soma(res.avisos, AVISO_PAGINACAO_IGNORADA)
                log.warning("página %d só com ids já vistos na busca: %s", n, url)
                return False
            ids_busca.update(p.ids)
            posicoes.append(p.posicoes)
            if e.expandida:
                # D121 item 3: a fonte completou a página com resultados de fora do pedido.
                log.info("página %d com a marca de expansão: busca encerrada em %s", n, url)
                return False
            if n == 1 and e.total is not None and e.page_size:
                ultima = max(1, math.ceil(e.total / e.page_size))
            if ultima is not None and n >= ultima:
                return False
            if n >= teto:
                rb.stop_reason = "max_pages"
                return False
            if busca.pagination is None:
                return False
