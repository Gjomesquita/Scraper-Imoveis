"""Execução de uma fonte pela API pública (D101): o que o CLI e a plataforma compartilham.

``executar_fonte`` monta as buscas pelo bloco ``search`` da spec, cria o ``Pipeline`` (com os
pós-processadores e o schema da vertical, D55/D49) e roda ``run_buscas``. O CLI usa as
mesmas peças (``prepara_buscas``, ``monta_guard``, ``monta_pipeline``); o caso com ``--url``
fica no CLI.
"""

from __future__ import annotations

import copy
import logging
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from pathlib import Path
from random import Random
from typing import Any
from urllib.parse import urlsplit

from scraper_engine.busca import BuscaMontada, monta_buscas
from scraper_engine.errors import ParamsError
from scraper_engine.fetch.arquivo import ArquivoFetcher
from scraper_engine.fetch.base import Fetcher
from scraper_engine.fetch.classificacao import hosts_permitidos
from scraper_engine.fetch.curl import CurlCffiFetcher
from scraper_engine.fetch.guard import Guard
from scraper_engine.fetch.relogio import Relogio
from scraper_engine.fetch.saude import HealthStore, MemoriaHealthStore
from scraper_engine.pipeline import Pipeline
from scraper_engine.result import RunResult
from scraper_engine.spec.models import SourceSpec
from scraper_engine.spec.vertical import load_vertical
from scraper_engine.verticais import VerticalRegistrada, valida_params

log = logging.getLogger("scraper_engine.execucao")


def eh_http(url: str) -> bool:
    """Diz se a URL é http(s)."""
    return url.split(":", 1)[0].lower() in ("http", "https") if ":" in url else False


def valida_hosts(urls: list[str], spec: SourceSpec) -> None:
    """Confere esquema e host das URLs contra os hosts da spec; ``ParamsError`` se falhar."""
    hosts = hosts_permitidos(spec)
    for url in urls:
        esquema = url.split(":", 1)[0].lower() if ":" in url else ""
        if esquema in ("http", "https"):
            host = (urlsplit(url).hostname or "").lower()
            if not host:
                raise ParamsError(f"URL {url!r}: sem host")
            if hosts and host not in hosts:
                permitidos = ", ".join(sorted(hosts))
                raise ParamsError(
                    f"URL {url!r}: host {host!r} fora dos hosts da spec ({permitidos})"
                )
        elif esquema != "file":
            raise ParamsError(
                f"URL {url!r}: esquema não suportado; use file://, http:// ou https://"
            )


def prepara_buscas(
    spec: SourceSpec, params: Mapping[str, Any], vertical: VerticalRegistrada | None
) -> tuple[dict[str, Any], list[BuscaMontada]]:
    """Valida ``params`` pelo modelo da vertical (D78) e monta as buscas (D80).

    Com ``vertical.params_da_busca`` (D120 item 3), as buscas são montadas com o que ela
    devolve para uma cópia dos validados; os validados devolvidos não mudam.

    Devolve os parâmetros validados e as buscas, já com os hosts conferidos. Sem ``vertical``
    (``--bruto``), os parâmetros não são validados. Erros levantam ``ParamsError``.
    """
    if spec.search is None:
        raise ParamsError(f"a spec da fonte {spec.source!r} não tem bloco search: use --url")
    validados: dict[str, Any] = dict(params)
    if vertical is not None and vertical.modelo_params is not None:
        validados = valida_params(vertical.modelo_params, validados)
    elif vertical is not None:
        log.warning(
            "a vertical %r não registra modelo de parâmetros: --params não validado",
            spec.vertical,
        )
    da_busca: Mapping[str, Any] = validados
    if vertical is not None and vertical.params_da_busca is not None:
        da_busca = vertical.params_da_busca(copy.deepcopy(validados))
    buscas = monta_buscas(spec, da_busca)
    for b in buscas:
        if not eh_http(b.url):
            raise ParamsError(f"busca {b.url!r}: só http(s) pagina (D68); use --url com file://")
    valida_hosts([b.url for b in buscas], spec)
    return validados, buscas


def monta_guard(
    spec: SourceSpec,
    fetcher: Fetcher | None,
    *,
    relogio: Relogio | None = None,
    rng: Random | None = None,
    store: HealthStore | None = None,
) -> tuple[Guard, CurlCffiFetcher | None]:
    """Cria o ``Guard`` da spec. Sem ``fetcher``, cria o ``CurlCffiFetcher`` (devolvido para
    quem chamou fechar). Sem ``store``, um ``MemoriaHealthStore`` novo (D70, D106)."""
    curl: CurlCffiFetcher | None = None
    if fetcher is None:
        curl = CurlCffiFetcher(impersonate=spec.fetch.impersonate, timeout_s=spec.fetch.timeout_s)
        fetcher = curl
    if store is None:
        store = MemoriaHealthStore()
    guard = Guard(spec, fetcher, store=store, relogio=relogio, rng=rng)
    return guard, curl


def monta_pipeline(
    spec: SourceSpec,
    params: Mapping[str, Any] | None,
    vertical: VerticalRegistrada | None,
    clock: Callable[[], datetime] | None,
    *,
    guard: Guard | None,
    debug_html: Path | None = None,
) -> Pipeline:
    """``Pipeline`` com os pós-processadores e o schema da vertical (sem ela, é bruto)."""
    return Pipeline(
        spec,
        ArquivoFetcher(),
        clock if clock is not None else (lambda: datetime.now(UTC)),
        posprocessadores=vertical.posprocessadores if vertical is not None else (),
        vertical=load_vertical(vertical.vertical_yaml) if vertical is not None else None,
        params=params,
        guard=guard,
        debug_html=debug_html,
    )


async def executar_fonte(
    spec: SourceSpec,
    params: Mapping[str, Any],
    *,
    vertical: VerticalRegistrada | None,
    fetcher: Fetcher | None = None,
    clock: Callable[[], datetime] | None = None,
    max_pages: int | None = None,
    debug_html: Path | None = None,
    relogio: Relogio | None = None,
    rng: Random | None = None,
    store: HealthStore | None = None,
) -> RunResult:
    """Roda a busca de uma fonte e devolve o ``RunResult`` (D101).

    As buscas vêm do bloco ``search`` da spec com ``params``, validados por
    ``vertical.modelo_params`` quando houver (``ParamsError`` em erro). Sem ``vertical``, roda
    como ``--bruto``: sem validação, pós-processadores nem schema. Sem ``fetcher``, cria o
    ``CurlCffiFetcher`` da spec e o fecha ao fim; sem ``clock``, usa ``datetime.now(UTC)``.
    O estado de saúde (espaçamento, disjuntor, orçamento por hora, robots.txt) mora em
    ``store``; sem ele, num ``MemoriaHealthStore`` novo, só desta chamada (D70). A plataforma
    passa o seu store para o estado atravessar chamadas e processos (D106). ``relogio`` e ``rng``
    são repassados ao ``Guard`` (espaçamento, disjuntor, orçamento e jitter); os testes os
    injetam para não esperar de verdade (D104, item 8). Sem eles, relógio do sistema e
    ``Random`` novo.
    """
    validados, buscas = prepara_buscas(spec, params, vertical)
    guard, curl = monta_guard(spec, fetcher, relogio=relogio, rng=rng, store=store)
    try:
        pipeline = monta_pipeline(
            spec, validados, vertical, clock, guard=guard, debug_html=debug_html
        )
        return await pipeline.run_buscas(buscas, max_pages)
    finally:
        if curl is not None:
            await curl.fechar()
