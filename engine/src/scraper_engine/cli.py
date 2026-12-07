"""CLI do engine (M12): ``scraper-engine scrape`` (ou ``python -m scraper_engine scrape``).

Uso na S4 (D54)::

    scraper-engine scrape --spec fonte.yaml --url file:///.../p1.html [--url ...]
                          [--params '{"chave": "valor"} | @arquivo.json | -'] [--bruto]

- stdout: só JSONL (UTF-8, ``\\n``), um item por linha (``output.dumps_line``).
- stderr: só JSON, uma linha por registro: os logs (``JsonFormatter``) e, ao fim de uma
  run, uma linha ``{"tipo": "estatisticas", ...}`` (ver ``estatisticas``).
- ``--url`` só aceita ``file://`` (D57); ``http(s)`` é erro de uso.
- ``--params`` (objeto JSON, ``@arquivo.json`` ou ``-`` para o stdin) vai só para os
  pós-processadores.
- A vertical vem do entry point com o nome do ``vertical:`` da spec (D55, ``verticais``);
  ``--bruto`` pula a vertical (sem pós-processadores nem schema).

Códigos de saída (D53, D59): 0 ``ok``/``ok_empty_verified``/``ok_empty_filtered``;
1 ``partial``; 2 ``failed``, spec inválida, vertical não instalada, URL não suportada
ou outro erro de uso.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import IO, Any, NoReturn

from scraper_engine.errors import SpecError, VerticalError
from scraper_engine.fetch.arquivo import ArquivoFetcher
from scraper_engine.logging import JsonFormatter
from scraper_engine.output.jsonl import dumps_line
from scraper_engine.pipeline import Pipeline
from scraper_engine.postprocess import PosProcessador
from scraper_engine.result import Outcome, RunResult
from scraper_engine.spec.models import load_spec
from scraper_engine.spec.vertical import VerticalSpec, load_vertical
from scraper_engine.verticais import VerticalRegistrada, descobrir_vertical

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
}

CarregarVertical = Callable[[str], VerticalRegistrada]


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
        required=True,
        action="append",
        dest="urls",
        help="URL a buscar (repetível); na S4 só file://",
    )
    scrape.add_argument(
        "--params",
        default=None,
        help="objeto JSON para os pós-processadores da vertical, @arquivo.json ou '-' (stdin)",
    )
    scrape.add_argument(
        "--bruto",
        action="store_true",
        help="pula a vertical: sem pós-processadores nem schema, só a extração da spec",
    )
    return raiz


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


def _valida_urls(urls: Sequence[str]) -> None:
    for url in urls:
        esquema = url.split(":", 1)[0].lower() if ":" in url else ""
        if esquema in ("http", "https"):
            raise _ErroDeUso(
                f"URL {url!r}: o fetch real (http/https) chega na S5; na S4 só file:// (D57)"
            )
        if esquema != "file":
            raise _ErroDeUso(f"URL {url!r}: esquema não suportado; use file://")


def estatisticas(
    res: RunResult, *, fonte: str, vertical: str, bruto: bool, codigo_saida: int
) -> dict[str, Any]:
    """Objeto de estatísticas emitido no stderr ao fim da run (uma linha JSON)."""
    return {
        "tipo": "estatisticas",
        "fonte": fonte,
        "vertical": vertical,
        "bruto": bruto,
        "outcome": res.outcome,
        "codigo_saida": codigo_saida,
        "n_paginas": res.n_paginas,
        "paginas": [
            {
                "url": p.url,
                "status": p.status,
                "itens_brutos": p.itens_brutos,
                "itens": p.itens,
                "erro": p.erro,
            }
            for p in res.paginas
        ],
        "itens_brutos": res.itens_brutos,
        "itens": len(res.itens),
        "total_anunciado": res.total_anunciado,
        "page_size": res.page_size,
        "descartados_por_motivo": res.descartados_por_motivo,
        "erros_normalizacao": res.erros_normalizacao,
        "enum_default_por_campo": res.enum_default_por_campo,
        "erros_schema": res.erros_schema,
        "erros": res.erros,
    }


def _monta_pipeline(
    args: argparse.Namespace, params: dict[str, Any], carregar_vertical: CarregarVertical
) -> Pipeline:
    spec = load_spec(args.spec)
    posprocessadores: Sequence[PosProcessador] = ()
    vertical: VerticalSpec | None = None
    if args.bruto:
        if params:
            log.warning("--bruto: --params ignorado (só os pós-processadores o usam)")
    else:
        registrada = carregar_vertical(spec.vertical)
        vertical = load_vertical(registrada.vertical_yaml)
        posprocessadores = registrada.posprocessadores
    return Pipeline(
        spec,
        ArquivoFetcher(),
        lambda: datetime.now(UTC),
        posprocessadores=posprocessadores,
        vertical=vertical,
        params=params,
    )


def _scrape(
    args: argparse.Namespace,
    stdout: IO[bytes],
    stderr: IO[str],
    stdin: IO[str],
    carregar_vertical: CarregarVertical,
) -> int:
    try:
        params = _le_params(args.params, stdin)
        _valida_urls(args.urls)
        pipeline = _monta_pipeline(args, params, carregar_vertical)
    except (_ErroDeUso, SpecError, VerticalError) as exc:
        log.error("%s", exc)
        return SAIDA_FALHA

    try:
        res = asyncio.run(pipeline.run(args.urls))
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
) -> int:
    """Roda o CLI e devolve o código de saída (não chama ``sys.exit``).

    Os fluxos e o carregador de vertical são injetáveis para testes em processo.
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
        return _scrape(args, saida, erro, entrada, carregar_vertical)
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
