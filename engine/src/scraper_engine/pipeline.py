"""Pipeline: fetch -> extract -> normalize."""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from typing import Any

from scraper_engine.errors import ExtractionError, NormalizationError, SpecError
from scraper_engine.extract.rsc_json import extract_rsc_json
from scraper_engine.fetch.base import Fetcher
from scraper_engine.normalize import NORMALIZERS, apply_chain, map_attributes
from scraper_engine.paths import get_path
from scraper_engine.result import PageResult, RunResult
from scraper_engine.spec.models import SourceSpec

log = logging.getLogger("scraper_engine.pipeline")

Clock = Callable[[], datetime]


def _soma(destino: dict[str, int], chave: str, n: int = 1) -> None:
    destino[chave] = destino.get(chave, 0) + n


def _iso_utc(momento: datetime) -> str:
    if momento.tzinfo is not None:
        momento = momento.astimezone(UTC)
    return momento.strftime("%Y-%m-%dT%H:%M:%SZ")


class Pipeline:
    """Busca as URLs, extrai os itens brutos e os normaliza conforme a spec.

    Ordem dos campos de cada item: ``fonte``, ``vertical``, os campos de ``fields`` na
    ordem da spec, ``atributos`` (se a spec tiver) e ``coletado_em`` (do relógio injetado).
    """

    def __init__(self, spec: SourceSpec, fetcher: Fetcher, clock: Clock) -> None:
        self.spec = spec
        self.fetcher = fetcher
        self.clock = clock
        self._valida_normalizadores()

    def _valida_normalizadores(self) -> None:
        usados: list[str] = [n for f in self.spec.fields.values() for n in f.parse]
        if self.spec.attributes:
            usados += [n for m in self.spec.attributes.map.values() for n in m.parse]
        desconhecidos = sorted({n for n in usados if n not in NORMALIZERS})
        if desconhecidos:
            raise SpecError(f"normalizadores desconhecidos na spec: {', '.join(desconhecidos)}")

    def _normaliza(self, bruto: dict[str, Any], res: RunResult, coletado_em: str) -> dict[str, Any]:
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
        item["coletado_em"] = coletado_em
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
            novos = [self._normaliza(b, res, coletado_em) for b in e.itens]
            pagina.itens = len(novos)
            res.itens.extend(novos)
            log.info("página ok: %s (%d itens)", url, len(novos))
        return res
