"""Pipeline: fetch -> extract -> normalize -> pós-processamento -> validação do schema."""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime
from types import MappingProxyType
from typing import Any

from scraper_engine.errors import ExtractionError, NormalizationError, SpecError
from scraper_engine.extract.rsc_json import extract_rsc_json
from scraper_engine.fetch.base import Fetcher
from scraper_engine.normalize import NORMALIZERS, apply_chain, map_attributes
from scraper_engine.paths import get_path
from scraper_engine.postprocess import ContextoPos, Descartar, PosProcessador
from scraper_engine.result import PageResult, RunResult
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
    ) -> None:
        self.spec = spec
        self.fetcher = fetcher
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

    async def run(self, urls: str | Sequence[str]) -> RunResult:
        """Processa as URLs em ordem. Falha de página vira erro explícito no resultado."""
        lista = [urls] if isinstance(urls, str) else list(urls)
        res = RunResult()
        ext = self.spec.extract
        coletado_em = _iso_utc(self.clock())
        for url in lista:
            resp = await self.fetcher.fetch(url)
            pagina = PageResult(url=url, status=resp.status)
            res.paginas.append(pagina)
            if resp.status != 200:
                pagina.erro = f"HTTP {resp.status}"
                res.erros.append(f"{url}: {pagina.erro}")
                log.warning("página com status %s: %s", resp.status, url)
                continue
            try:
                e = extract_rsc_json(
                    resp.text, ext.items_key, ext.require, ext.total_key, ext.page_size_key
                )
            except ExtractionError as exc:
                pagina.erro = f"extração: {exc}"
                res.erros.append(f"{url}: {pagina.erro}")
                log.warning("falha de extração em %s: %s", url, exc)
                continue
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
            log.info("página ok: %s (%d itens)", url, len(novos))
        return res
