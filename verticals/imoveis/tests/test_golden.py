"""Golden: spec da OLX + fixtures reduzidas = `expected.jsonl` (D46).

Regrava com `UPDATE_GOLDEN=1 uv run pytest verticals/imoveis/tests/test_golden.py`
e revise o diff antes de commitar.
"""

from __future__ import annotations

import asyncio
import os
from datetime import UTC, datetime
from pathlib import Path

import pytest
from scraper_engine import FakeFetcher, Pipeline, load_spec
from scraper_engine.output import write_jsonl

AQUI = Path(__file__).parent
FIXTURES = AQUI / "fixtures" / "olx"
SPEC = AQUI.parent / "src" / "scraper_imoveis" / "sources" / "olx-imoveis.yaml"
RELOGIO = datetime(2026, 12, 7, 12, 0, 0, tzinfo=UTC)
URL = "https://fixture.invalid/pagina"
CASOS = sorted(p.name for p in FIXTURES.iterdir() if p.is_dir())


def rodar(caso: str) -> tuple[object, str]:
    pagina = FIXTURES / caso / "page.html"
    pipeline = Pipeline(load_spec(SPEC), FakeFetcher({URL: pagina}), lambda: RELOGIO)
    resultado = asyncio.run(pipeline.run(URL))
    destino = FIXTURES / caso / ".saida.tmp"
    write_jsonl(resultado.itens, destino)
    texto = destino.read_text(encoding="utf-8")
    destino.unlink()
    return resultado, texto


@pytest.mark.parametrize("caso", CASOS)
def test_golden(caso: str) -> None:
    resultado, texto = rodar(caso)
    esperado = FIXTURES / caso / "expected.jsonl"
    if os.environ.get("UPDATE_GOLDEN") == "1":
        esperado.write_text(texto, encoding="utf-8", newline="\n")
    assert esperado.exists(), "sem golden: rode com UPDATE_GOLDEN=1"
    assert texto == esperado.read_text(encoding="utf-8")
    assert resultado.erros == []
    assert sum(resultado.erros_normalizacao.values()) == 0


@pytest.mark.parametrize("caso", ["aluguel_pagina_completa", "venda_pagina_completa"])
def test_pagina_completa(caso: str) -> None:
    resultado, _ = rodar(caso)
    assert len(resultado.itens) == 50
    assert resultado.itens_brutos == 57
    assert sum(resultado.descartados_por_motivo.values()) == 7
    assert resultado.total_anunciado is None  # a spec ainda não declara total_key
