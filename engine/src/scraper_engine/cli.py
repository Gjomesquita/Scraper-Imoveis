"""CLI do engine (M12): ``scraper-engine scrape`` (ou ``python -m scraper_engine scrape``).

Uso (D54, D72, D80, D81, D84)::

    scraper-engine scrape --spec fonte.yaml (--url URL [--url ...] | --params OBJETO)
                          [--params '{"chave": "valor"} | @arquivo.json | -'] [--bruto]
                          [--max-pages N] [--debug-html PASTA] [--log-level INFO]

- stdout: só JSONL (UTF-8, ``\\n``), um item por linha (``output.dumps_line``).
- stderr: só JSON, uma linha por registro: os logs (``JsonFormatter``) e, ao fim de uma
  run, uma linha ``{"tipo": "estatisticas", ...}`` (ver ``estatisticas``).
- ``--url`` aceita ``file://`` (lido do disco, sem espaçamento, disjuntor, orçamento nem
  robots, D68) e ``http(s)`` (``CurlCffiFetcher`` atrás do ``Guard``, S5a). O host de uma URL
  http(s) tem de estar nos hosts da spec (``guards.allowed_hosts`` ou o da ``base_url``).
- Estado de saúde (disjuntor, espaçamento, orçamento por hora, robots.txt) só em memória do
  processo (D70).
- ``--params`` (objeto JSON, ``@arquivo.json`` ou ``-`` para o stdin):
  - com ``--url``: vai só para os pós-processadores, sem validação (D54, D80); as URLs são
    buscadas como estão, sem paginação; ``--max-pages`` é ignorado com aviso;
  - sem ``--url``: é validado pelo ``modelo_params`` da vertical (D78; erro é código 2), e
    o objeto validado monta as buscas pelo bloco ``search`` da spec (uma por elemento do
    parâmetro de ``expand``), paginadas pelo bloco ``pagination`` até ``--max-pages`` (ou
    ``pagination.max_pages``), e também vai para os pós-processadores. As URLs montadas
    passam pela mesma checagem de hosts; ``file://`` não pagina (D68). Com ``--bruto``, o
    objeto monta as URLs sem validação (não há vertical).
- ``--debug-html PASTA`` grava o corpo de cada página buscada em ``PASTA/pagina-NNN.html``
  (D84); a pasta é criada se faltar, e o log avisa se ela não estiver ignorada pelo git.
- A vertical vem do entry point com o nome do ``vertical:`` da spec (D55, ``verticais``);
  ``--bruto`` pula a vertical (sem pós-processadores nem schema).

Códigos de saída (D53, D59, D66): 0 ``ok``/``ok_empty_verified``/``ok_empty_filtered``;
1 ``partial``; 2 ``failed``, ``skipped_breaker``, ``skipped_budget``, spec inválida, vertical
não instalada, URL não suportada ou outro erro de uso.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import random
import shutil
import subprocess
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import IO, Any, NoReturn
from urllib.parse import urlsplit

from scraper_engine.busca import BuscaMontada, monta_buscas
from scraper_engine.errors import ParamsError, SpecError, VerticalError
from scraper_engine.fetch.arquivo import ArquivoFetcher
from scraper_engine.fetch.base import Fetcher
from scraper_engine.fetch.classificacao import hosts_permitidos
from scraper_engine.fetch.curl import CurlCffiFetcher
from scraper_engine.fetch.guard import Guard
from scraper_engine.fetch.relogio import Relogio
from scraper_engine.fetch.saude import MemoriaHealthStore
from scraper_engine.logging import JsonFormatter
from scraper_engine.output.jsonl import dumps_line
from scraper_engine.pipeline import Pipeline
from scraper_engine.postprocess import PosProcessador
from scraper_engine.result import Outcome, RunResult
from scraper_engine.spec.models import SourceSpec, load_spec
from scraper_engine.spec.vertical import VerticalSpec, load_vertical
from scraper_engine.verticais import VerticalRegistrada, descobrir_vertical, valida_params

log = logging.getLogger("scraper_engine.cli")

SAIDA_OK = 0
SAIDA_PARCIAL = 1
SAIDA_FALHA = 2

#: Código de saída por desfecho (D53).
CODIGO_POR_OUTCOME: Mapping[Outcome, int] = {
    "ok": SAIDA_OK,
    "ok_empty_verified": SAIDA_OK,
    "ok_empty_filtered": SAIDA_OK,
    "partial": SAIDA_PARCIAL,
    "failed": SAIDA_FALHA,
    "skipped_breaker": SAIDA_FALHA,
    "skipped_budget": SAIDA_FALHA,
}

#: Níveis aceitos por ``--log-level`` (D72).
NIVEIS_DE_LOG = ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")

#: O que o CLI diz sobre onde fica o estado de saúde (D70).
ESTADO_SAUDE = "memoria_do_processo"

CarregarVertical = Callable[[str], VerticalRegistrada]

#: Diz se a pasta está ignorada pelo git: ``True``/``False``, ou ``None`` se não deu para saber
#: (git ausente, pasta fora de um repositório).
VerificaIgnorado = Callable[[Path], bool | None]


def pasta_ignorada_pelo_git(pasta: Path) -> bool | None:
    """``git check-ignore`` sobre a pasta (D84). ``None`` sem git ou fora de repositório."""
    git = shutil.which("git")
    if git is None:
        return None
    try:
        proc = subprocess.run(  # noqa: S603 (executável resolvido, argumentos fixos)
            [git, "-C", str(pasta), "check-ignore", "-q", str(pasta.resolve())],
            capture_output=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode == 0:
        return True
    if proc.returncode == 1:
        return False
    return None


class _ErroDeUso(Exception):
    """Erro antes da run (argumentos, spec, vertical, URL): sai com código 2."""


class _Parser(argparse.ArgumentParser):
    """``argparse`` que não escreve texto livre no stderr: erro vira ``_ErroDeUso``."""

    def error(self, message: str) -> NoReturn:
        raise _ErroDeUso(f"{self.prog}: {message}")


def _parser() -> argparse.ArgumentParser:
    raiz = _Parser(prog="scraper-engine", description="Motor de scraping dirigido por specs.")
    sub = raiz.add_subparsers(dest="comando", required=True, parser_class=_Parser)
    scrape = sub.add_parser(
        "scrape",
        help="roda uma spec sobre URLs e emite JSONL no stdout",
        description="Roda a spec sobre as URLs; JSONL no stdout, logs e estatísticas no stderr.",
    )
    scrape.add_argument("--spec", required=True, help="YAML da spec da fonte")
    scrape.add_argument(
        "--url",
        action="append",
        dest="urls",
        default=None,
        help="URL a buscar como está, sem paginação (repetível): file://, http:// ou https://",
    )
    scrape.add_argument(
        "--params",
        default=None,
        help=(
            "objeto JSON de parâmetros (@arquivo.json ou '-' para o stdin); sem --url, "
            "monta as buscas pelo bloco search da spec"
        ),
    )
    scrape.add_argument(
        "--max-pages",
        type=_inteiro_positivo,
        default=None,
        help="teto de páginas por busca (padrão: pagination.max_pages da spec)",
    )
    scrape.add_argument(
        "--debug-html",
        metavar="PASTA",
        default=None,
        help="grava o HTML de cada página buscada nesta pasta (fora do git: dados de terceiros)",
    )
    scrape.add_argument(
        "--bruto",
        action="store_true",
        help="pula a vertical: sem pós-processadores nem schema, só a extração da spec",
    )
    scrape.add_argument(
        "--log-level",
        default="INFO",
        type=str.upper,
        choices=NIVEIS_DE_LOG,
        help="nível dos logs no stderr (padrão INFO)",
    )
    return raiz


def _inteiro_positivo(valor: str) -> int:
    try:
        n = int(valor)
    except ValueError:
        raise argparse.ArgumentTypeError(f"inteiro inválido: {valor!r}") from None
    if n < 1:
        raise argparse.ArgumentTypeError(f"deve ser >= 1: {valor!r}")
    return n


def _le_params(valor: str | None, stdin: IO[str]) -> dict[str, Any]:
    if valor is None:
        return {}
    if valor == "-":
        texto = stdin.read()
    elif valor.startswith("@"):
        # D61: `@arquivo.json` lê o objeto de um arquivo.
        try:
            texto = Path(valor[1:]).read_text(encoding="utf-8")
        except OSError as exc:
            raise _ErroDeUso(f"--params: não foi possível ler {valor[1:]!r}: {exc}") from exc
    else:
        texto = valor
    try:
        params = json.loads(texto)
    except json.JSONDecodeError as exc:
        raise _ErroDeUso(f"--params não é JSON válido: {exc}") from exc
    if not isinstance(params, dict):
        raise _ErroDeUso(f"--params deve ser um objeto JSON, recebeu {type(params).__name__}")
    return params


def _eh_http(url: str) -> bool:
    return url.split(":", 1)[0].lower() in ("http", "https") if ":" in url else False


def _valida_urls(urls: Sequence[str], spec: SourceSpec) -> None:
    hosts = hosts_permitidos(spec)
    for url in urls:
        esquema = url.split(":", 1)[0].lower() if ":" in url else ""
        if esquema in ("http", "https"):
            host = (urlsplit(url).hostname or "").lower()
            if not host:
                raise _ErroDeUso(f"URL {url!r}: sem host")
            if hosts and host not in hosts:
                permitidos = ", ".join(sorted(hosts))
                raise _ErroDeUso(
                    f"URL {url!r}: host {host!r} fora dos hosts da spec ({permitidos})"
                )
        elif esquema != "file":
            raise _ErroDeUso(
                f"URL {url!r}: esquema não suportado; use file://, http:// ou https://"
            )


def estatisticas(
    res: RunResult,
    *,
    fonte: str,
    vertical: str,
    bruto: bool,
    codigo_saida: int,
    robots_policy: str = "strict",
) -> dict[str, Any]:
    """Objeto de estatísticas emitido no stderr ao fim da run (uma linha JSON)."""
    return {
        "tipo": "estatisticas",
        "fonte": fonte,
        "vertical": vertical,
        "bruto": bruto,
        "outcome": res.outcome,
        "codigo_saida": codigo_saida,
        "stop_reason": res.stop_reason,
        "robots_policy": robots_policy,
        "estado_saude": ESTADO_SAUDE,
        "n_paginas": res.n_paginas,
        "paginas": [
            {
                "url": p.url,
                "status": p.status,
                "itens_brutos": p.itens_brutos,
                "itens": p.itens,
                "erro": p.erro,
                "tipo": p.tipo,
                "duplicados": p.duplicados,
            }
            for p in res.paginas
        ],
        "buscas": [b.como_dict() for b in res.buscas],
        "itens_brutos": res.itens_brutos,
        "itens": len(res.itens),
        "duplicados": res.duplicados,
        "total_anunciado": res.total_anunciado,
        "page_size": res.page_size,
        "descartados_por_motivo": res.descartados_por_motivo,
        "erros_normalizacao": res.erros_normalizacao,
        "enum_default_por_campo": res.enum_default_por_campo,
        "erros_schema": res.erros_schema,
        "avisos": res.avisos,
        "itens_ubiquos": res.itens_ubiquos,
        "falhas_por_tipo": res.falhas_por_tipo,
        "requisicoes": [r.como_dict() for r in res.requisicoes],
        "disjuntor": res.disjuntor,
        "espacamento": res.espacamento,
        "orcamento": res.orcamento,
        "erros": res.erros,
    }


@dataclass
class _Injecao:
    """Dublês para testes em processo: o fetcher http(s), o relógio e o gerador do jitter."""

    fetcher_http: Fetcher | None = None
    relogio: Relogio | None = None
    rng: random.Random | None = None
    verifica_ignorado: VerificaIgnorado = pasta_ignorada_pelo_git


@dataclass
class _Montagem:
    """O que ``_monta_pipeline`` entrega a ``_scrape``."""

    pipeline: Pipeline
    curl: CurlCffiFetcher | None
    urls: list[str]
    buscas: list[BuscaMontada] | None
    max_pages: int | None


def _pasta_debug(valor: str, verifica_ignorado: VerificaIgnorado) -> Path:
    pasta = Path(valor)
    try:
        pasta.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise _ErroDeUso(f"--debug-html: não foi possível criar {valor!r}: {exc}") from exc
    ignorada = verifica_ignorado(pasta)
    if ignorada is False:
        log.warning(
            "--debug-html: a pasta %s não está ignorada pelo git; o HTML tem dados de "
            "terceiros e não deve ser versionado (D41, D84)",
            pasta,
        )
    elif ignorada is None:
        log.info("--debug-html: não foi possível saber se %s está ignorada pelo git", pasta)
    return pasta


def _monta_buscas(
    spec: SourceSpec, params: dict[str, Any], registrada: VerticalRegistrada | None
) -> tuple[dict[str, Any], list[BuscaMontada]]:
    """Valida ``params`` pelo modelo da vertical (D78) e monta as buscas (D80)."""
    if spec.search is None:
        raise _ErroDeUso(f"a spec da fonte {spec.source!r} não tem bloco search: use --url")
    if registrada is not None and registrada.modelo_params is not None:
        params = valida_params(registrada.modelo_params, params)
    elif registrada is not None:
        log.warning(
            "a vertical %r não registra modelo de parâmetros: --params não validado",
            spec.vertical,
        )
    buscas = monta_buscas(spec, params)
    for b in buscas:
        if not _eh_http(b.url):
            raise _ErroDeUso(f"busca {b.url!r}: só http(s) pagina (D68); use --url com file://")
    return params, buscas


def _monta_pipeline(
    args: argparse.Namespace,
    params: dict[str, Any] | None,
    carregar_vertical: CarregarVertical,
    injecao: _Injecao,
) -> _Montagem:
    spec = load_spec(args.spec)
    urls: list[str] = list(args.urls or [])
    if urls:
        _valida_urls(urls, spec)
        if args.max_pages is not None:
            log.warning("--max-pages ignorado: com --url não há paginação (D80)")
    elif params is None:
        raise _ErroDeUso("informe --url ou --params (sem --url, as buscas vêm de --params)")
    posprocessadores: Sequence[PosProcessador] = ()
    vertical: VerticalSpec | None = None
    registrada: VerticalRegistrada | None = None
    if args.bruto:
        if params and urls:
            log.warning("--bruto: --params ignorado (só os pós-processadores o usam)")
    else:
        registrada = carregar_vertical(spec.vertical)
        vertical = load_vertical(registrada.vertical_yaml)
        posprocessadores = registrada.posprocessadores
    buscas: list[BuscaMontada] | None = None
    if not urls:
        params, buscas = _monta_buscas(spec, params or {}, registrada)
        urls = [b.url for b in buscas]
        _valida_urls(urls, spec)
    debug_html = (
        _pasta_debug(args.debug_html, injecao.verifica_ignorado)
        if args.debug_html is not None
        else None
    )
    guard: Guard | None = None
    curl: CurlCffiFetcher | None = None
    if any(_eh_http(u) for u in urls):
        fetcher_http = injecao.fetcher_http
        if fetcher_http is None:
            curl = CurlCffiFetcher(
                impersonate=spec.fetch.impersonate, timeout_s=spec.fetch.timeout_s
            )
            fetcher_http = curl
        guard = Guard(
            spec,
            fetcher_http,
            store=MemoriaHealthStore(),
            relogio=injecao.relogio,
            rng=injecao.rng,
        )
    pipeline = Pipeline(
        spec,
        ArquivoFetcher(),
        lambda: datetime.now(UTC),
        posprocessadores=posprocessadores,
        vertical=vertical,
        params=params,
        guard=guard,
        debug_html=debug_html,
    )
    return _Montagem(pipeline, curl, urls, buscas, args.max_pages)


async def _executa(m: _Montagem) -> RunResult:
    try:
        if m.buscas is not None:
            return await m.pipeline.run_buscas(m.buscas, m.max_pages)
        return await m.pipeline.run(m.urls)
    finally:
        if m.curl is not None:
            await m.curl.fechar()


def _scrape(
    args: argparse.Namespace,
    stdout: IO[bytes],
    stderr: IO[str],
    stdin: IO[str],
    carregar_vertical: CarregarVertical,
    injecao: _Injecao,
) -> int:
    try:
        params = _le_params(args.params, stdin) if args.params is not None else None
        montagem = _monta_pipeline(args, params, carregar_vertical, injecao)
    except (_ErroDeUso, SpecError, VerticalError, ParamsError) as exc:
        log.error("%s", exc)
        return SAIDA_FALHA
    pipeline = montagem.pipeline

    try:
        res = asyncio.run(_executa(montagem))
    except Exception:
        log.exception("falha inesperada durante a run")
        return SAIDA_FALHA

    for item in res.itens:
        stdout.write((dumps_line(item) + "\n").encode("utf-8"))
    stdout.flush()
    codigo = CODIGO_POR_OUTCOME[res.outcome]
    stats = estatisticas(
        res,
        fonte=pipeline.spec.source,
        vertical=pipeline.spec.vertical,
        bruto=bool(args.bruto),
        codigo_saida=codigo,
        robots_policy=pipeline.spec.robots_policy,
    )
    stderr.write(json.dumps(stats, ensure_ascii=False, separators=(",", ":")) + "\n")
    stderr.flush()
    return codigo


def main(
    argv: Sequence[str] | None = None,
    *,
    stdout: IO[bytes] | None = None,
    stderr: IO[str] | None = None,
    stdin: IO[str] | None = None,
    carregar_vertical: CarregarVertical = descobrir_vertical,
    fetcher_http: Fetcher | None = None,
    relogio: Relogio | None = None,
    rng: random.Random | None = None,
    verifica_ignorado: VerificaIgnorado = pasta_ignorada_pelo_git,
) -> int:
    """Roda o CLI e devolve o código de saída (não chama ``sys.exit``).

    Os fluxos, o carregador de vertical, o fetcher http(s) (no lugar do ``CurlCffiFetcher``),
    o relógio, o gerador do jitter do ``Guard`` e a verificação de pasta ignorada pelo git
    (``--debug-html``) são injetáveis para testes em processo.
    Durante a chamada, o logger raiz escreve JSON no ``stderr`` (inclusive os logs das
    verticais); o handler é removido ao final.
    """
    saida = stdout if stdout is not None else sys.stdout.buffer
    erro = stderr if stderr is not None else sys.stderr
    entrada = stdin if stdin is not None else sys.stdin

    raiz = logging.getLogger()
    nivel_anterior = raiz.level
    handler = logging.StreamHandler(erro)
    handler.setFormatter(JsonFormatter())
    raiz.addHandler(handler)
    raiz.setLevel(logging.INFO)
    try:
        try:
            args = _parser().parse_args(argv)
        except _ErroDeUso as exc:
            log.error("%s", exc)
            return SAIDA_FALHA
        raiz.setLevel(args.log_level)
        injecao = _Injecao(
            fetcher_http=fetcher_http,
            relogio=relogio,
            rng=rng,
            verifica_ignorado=verifica_ignorado,
        )
        return _scrape(args, saida, erro, entrada, carregar_vertical, injecao)
    finally:
        raiz.removeHandler(handler)
        raiz.setLevel(nivel_anterior)


def executar() -> int:
    """Ponto de entrada do script de console: força UTF-8 no stderr e no stdin e roda ``main``."""
    for fluxo in (sys.stderr, sys.stdin):
        reconfigurar = getattr(fluxo, "reconfigure", None)
        if reconfigurar is not None:
            reconfigurar(encoding="utf-8", errors="backslashreplace")
    return main()
