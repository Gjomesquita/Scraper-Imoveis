"""Golden da vertical: spec da OLX + pós-processadores + schema = `expected_imoveis.jsonl`.

Complementa `test_golden.py` (que guarda só a extração, D46). Regrava com
`UPDATE_GOLDEN=1 uv run pytest verticals/imoveis/tests/test_golden_imoveis.py`.
"""

from __future__ import annotations

import asyncio
import os
from datetime import UTC, datetime
from pathlib import Path

import pytest
from scraper_engine import FakeFetcher, Pipeline, load_spec, load_vertical
from scraper_engine.output import dumps_line
from scraper_imoveis.postprocess import POSPROCESSADORES, caminho_spec, caminho_vertical

FIXTURES = Path(__file__).parent / "fixtures" / "olx"
RELOGIO = datetime(2026, 12, 7, 12, 0, 0, tzinfo=UTC)
URL = "https://fixture.invalid/pagina"
CASOS = sorted(p.name for p in FIXTURES.iterdir() if p.is_dir())


@pytest.mark.parametrize("caso", CASOS)
def test_golden_imoveis(caso: str) -> None:
    pipeline = Pipeline(
        load_spec(caminho_spec("olx-imoveis")),
        FakeFetcher({URL: FIXTURES / caso / "page.html"}),
        lambda: RELOGIO,
        posprocessadores=POSPROCESSADORES,
        vertical=load_vertical(caminho_vertical()),
    )
    resultado = asyncio.run(pipeline.run(URL))
    texto = "".join(dumps_line(item) + "\n" for item in resultado.itens)
    esperado = FIXTURES / caso / "expected_imoveis.jsonl"
    if os.environ.get("UPDATE_GOLDEN") == "1":
        esperado.write_text(texto, encoding="utf-8", newline="\n")
    assert esperado.exists(), "sem golden: rode com UPDATE_GOLDEN=1"
    assert texto == esperado.read_text(encoding="utf-8")
    assert resultado.erros == []
    assert resultado.erros_schema == {}
    assert not any(k.startswith("pos") for k in resultado.descartados_por_motivo)
