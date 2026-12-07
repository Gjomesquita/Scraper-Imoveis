"""Ponta a ponta: CLI `scraper-engine scrape` + vertical de imóveis instalada + fixtures da OLX.

Compara com `expected_imoveis.jsonl` campo a campo, menos `coletado_em` (D58).
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
VERTICAL = RAIZ / "verticals" / "imoveis"
SPEC = VERTICAL / "src" / "scraper_imoveis" / "sources" / "olx-imoveis.yaml"
FIXTURES = VERTICAL / "tests" / "fixtures" / "olx"
CASOS = sorted(p.name for p in FIXTURES.iterdir() if p.is_dir())
ISO_UTC = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")


def scrape(*args: str) -> subprocess.CompletedProcess[bytes]:
    comando = [sys.executable, "-m", "scraper_engine", "scrape", "--spec", str(SPEC), *args]
    return subprocess.run(comando, capture_output=True, check=False)  # noqa: S603


def linhas_json(texto: bytes) -> list[dict[str, object]]:
    return [json.loads(linha) for linha in texto.decode("utf-8").splitlines() if linha]


def sem_coleta(item: dict[str, object]) -> dict[str, object]:
    copia = dict(item)
    coletado = copia.pop("coletado_em")
    assert isinstance(coletado, str)
    assert ISO_UTC.match(coletado)
    return copia


@pytest.mark.parametrize("caso", CASOS)
def test_cli_reproduz_o_golden_da_vertical(caso: str) -> None:
    proc = scrape("--url", (FIXTURES / caso / "page.html").as_uri())
    assert proc.returncode == 0, proc.stderr.decode("utf-8", "replace")
    assert b"\r" not in proc.stdout
    saida = [sem_coleta(i) for i in linhas_json(proc.stdout)]
    esperado_txt = (FIXTURES / caso / "expected_imoveis.jsonl").read_bytes()
    esperado = [sem_coleta(i) for i in linhas_json(esperado_txt)]
    assert saida == esperado
    stats = [r for r in linhas_json(proc.stderr) if r.get("tipo") == "estatisticas"]
    assert len(stats) == 1
    assert stats[0]["outcome"] == "ok"
    assert stats[0]["erros_schema"] == {}


def test_cli_filtro_de_cidade_via_params() -> None:
    pagina = (FIXTURES / "aluguel_pagina_completa" / "page.html").as_uri()
    proc = scrape("--url", pagina, "--params", json.dumps({"cidade": "São Paulo"}))
    assert proc.returncode == 0, proc.stderr.decode("utf-8", "replace")
    itens = linhas_json(proc.stdout)
    assert itens
    assert all(i["cidade"] == "São Paulo" for i in itens)


def test_cli_recusa_http_fora_do_host_da_spec() -> None:
    """S5a: http(s) só no host da `base_url` da spec; fora dele é erro de uso, sem requisição."""
    proc = scrape("--url", "https://fixture.invalid/pagina")
    assert proc.returncode == 2
    assert proc.stdout == b""
