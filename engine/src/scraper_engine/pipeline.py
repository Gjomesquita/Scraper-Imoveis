"""Pipeline: fetch -> extract -> normalize -> pós-processamento -> validação do schema."""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime
from functools import partial
from types import MappingProxyType
from typing import Any
from urllib.parse import urlsplit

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
from scraper_engine.result import PageResult, Pulado, RunResult, StopReason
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
    ) -> None:
        self.spec = spec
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

    def _processa(
        self, bruto: dict[str, Any], res: RunResult, url: str, coletado_em: str
    ) -> dict[str, Any] | None:
        item = self._pos_processa(self._normaliza(bruto, res), res, url)
        if item is None:
            return None
        item = self._ordena(item, coletado_em)
        if self.vertical is not None:
            for erro in erros_do_item(self.vertical, item):
                _soma(res.erros_schema, erro)
        return item

    # ------------------------------------------------------------ veredito de conteúdo

    def _avalia_conteudo(self, resp: FetchResult, caixa: dict[str, Any]) -> Classificacao:
        """Extrai e julga a página (S2, seção 6; D65 ``expect``); guarda a extração em ``caixa``.

        Array ausente vira ``payload_missing``; vazio sem total 0 declarado ou razão de
        válidos abaixo de ``min_valid_ratio`` vira ``layout_broken`` (D66).
        """
        ext, exp = self.spec.extract, self.spec.expect
        caixa.clear()
        try:
            e = extract_rsc_json(
                resp.text, ext.items_key, ext.require, ext.total_key, ext.page_size_key
            )
        except ExtractionError as exc:
            return Classificacao(Kind.PAYLOAD_MISSING, motivo=f"extração: {exc}")
        caixa["extracao"] = e
        if e.itens_brutos == 0:
            if e.total == 0:
                return OK
            declarado = "sem total declarado" if e.total is None else f"total declarado {e.total}"
            return Classificacao(Kind.LAYOUT_BROKEN, motivo=f"página vazia {declarado}")
        razao = len(e.itens) / e.itens_brutos
        if razao < exp.min_valid_ratio:
            caixa["manter_itens"] = True
            return Classificacao(
                Kind.LAYOUT_BROKEN,
                motivo=(
                    f"{len(e.itens)} de {e.itens_brutos} itens válidos ({razao:.2f}), "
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
        self, e: RscExtraction, res: RunResult, pagina: PageResult, url: str, coletado_em: str
    ) -> None:
        pagina.itens_brutos = e.itens_brutos
        res.itens_brutos += e.itens_brutos
        for motivo, n in e.descartados.items():
            _soma(res.descartados_por_motivo, motivo, n)
        if res.total_anunciado is None:
            res.total_anunciado = e.total
        if res.page_size is None:
            res.page_size = e.page_size
        processados = (self._processa(b, res, url, coletado_em) for b in e.itens)
        novos = [item for item in processados if item is not None]
        pagina.itens = len(novos)
        res.itens.extend(novos)

    # ------------------------------------------------------------ busca

    def _usa_guard(self, url: str) -> bool:
        return self.guard is not None and urlsplit(url).scheme.lower() in ("http", "https")

    async def _busca_direta(
        self, url: str, caixa: dict[str, Any]
    ) -> tuple[FetchResult, Classificacao]:
        """Sem ``Guard`` (``file://`` e fetchers injetados): só classificação de conteúdo (D68)."""
        resp = await self.fetcher.fetch(url)
        cl = classifica(resp, self.spec.fetch.guards, 0.0, transporte=False)
        if cl.ok:
            cl = self._avalia_conteudo(resp, caixa)
        return resp, cl

    def _para(
        self, res: RunResult, motivo: StopReason, erro: str, pulado: Pulado | None = None
    ) -> None:
        res.stop_reason = motivo
        res.erros.append(erro)
        if pulado is not None and not res.paginas:
            res.pulado = pulado
        log.warning("run interrompida (%s): %s", motivo, erro)

    async def run(self, urls: str | Sequence[str]) -> RunResult:
        """Processa as URLs em ordem. Falha de página vira erro explícito no resultado.

        Uma página com falha não impede as seguintes; a run para (``stop_reason``) quando o
        disjuntor ou o orçamento não deixam buscar, quando o domínio pede pausa longa e
        quando o robots.txt está indisponível em ``strict`` (D66, D67, D71).
        """
        lista = [urls] if isinstance(urls, str) else list(urls)
        res = RunResult()
        coletado_em = _iso_utc(self.clock())
        guard = self.guard
        if guard is not None:
            guard.iniciar_run()
            if self.spec.robots_policy == "ignore" and any(self._usa_guard(u) for u in lista):
                log.info("robots_policy ignore: o robots.txt não é buscado nem respeitado (M14)")
        for url in lista:
            caixa: dict[str, Any] = {}
            parada: StopReason | None = None
            if guard is not None and self._usa_guard(url):
                try:
                    busca = await guard.buscar(url, partial(self._avalia_conteudo, caixa=caixa))
                except DisjuntorAberto as exc:
                    self._para(res, "breaker", f"{url}: {exc}", "skipped_breaker")
                    break
                except OrcamentoEsgotado as exc:
                    pulado: Pulado | None = "skipped_budget" if exc.motivo == "hora" else None
                    self._para(res, "budget", f"{url}: {exc}", pulado)
                    break
                except (DominioEmPausa, RobotsIndisponivel) as exc:
                    self._para(res, "error", f"{url}: {exc}")
                    break
                except RobotsProibe as exc:
                    res.paginas.append(PageResult(url=url, status=None, erro=str(exc)))
                    res.erros.append(f"{url}: {exc}")
                    log.warning("%s", exc)
                    continue
                resp, cl, parada = busca.resp, busca.classificacao, busca.parada
            else:
                resp, cl = await self._busca_direta(url, caixa)
            pagina = PageResult(
                url=url, status=resp.status if resp is not None else None, tipo=cl.kind.value
            )
            res.paginas.append(pagina)
            extracao: RscExtraction | None = caixa.get("extracao")
            if extracao is not None:
                self._registra_avisos(extracao, res, url)
            if extracao is not None and (cl.ok or caixa.get("manter_itens")):
                self._consome(extracao, res, pagina, url, coletado_em)
            if not cl.ok:
                pagina.erro = cl.motivo or cl.kind.value
                res.erros.append(f"{url}: {pagina.erro}")
                log.warning("página com falha (%s): %s: %s", cl.kind.value, url, pagina.erro)
            else:
                log.info("página ok: %s (%d itens)", url, pagina.itens)
            if parada is not None:
                res.stop_reason = parada
                break
        if guard is not None:
            res.requisicoes = list(guard.requisicoes)
            res.disjuntor, res.espacamento, res.orcamento = guard.instantaneo()
        return res
