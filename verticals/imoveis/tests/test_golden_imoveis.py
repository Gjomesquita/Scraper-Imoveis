"""Golden da vertical: spec da OLX + pós-processadores + schema = `expected_imoveis.jsonl`.

Complementa `test_golden.py` (que guarda só a extração, D46) e roda cada fixture do mesmo
jeito: página 1 de uma busca na URL e com o índice pedidos do meta (D93). Regrava com
`UPDATE_GOLDEN=1 uv run pytest verticals/imoveis/tests/test_golden_imoveis.py`.
"""

from __future__ import annotations

import asyncio
import json
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import pytest
from scraper_engine import (
    BuscaMontada,
    FakeFetcher,
    Pipeline,
    RunResult,
    load_spec,
    load_vertical,
)
from scraper_engine.output import dumps_line
from scraper_imoveis.postprocess import POSPROCESSADORES, caminho_spec, caminho_vertical

FIXTURES = Path(__file__).parent / "fixtures" / "olx"
RELOGIO = datetime(2026, 12, 7, 12, 0, 0, tzinfo=UTC)
CASOS = sorted(p.name for p in FIXTURES.iterdir() if p.is_dir())
OLX = "https://www.olx.com.br"
#: URL das fixtures de caso, que não registram a busca de origem (a mesma de `test_golden.py`).
URL_SEM_META = f"{OLX}/imoveis/fixture"
#: Fixtures cuja página nunca vira resultado: o canônico não confere com o pedido (D90).
REDIRECIONADAS = {"fallback_slug_inexistente"}


def meta(caso: str) -> dict[str, Any]:
    dados: dict[str, Any] = json.loads(
        (FIXTURES / caso / "page.meta.json").read_text(encoding="utf-8")
    )
    return dados


def busca_da_fixture(caso: str) -> BuscaMontada:
    """A busca que pediu a página: URL e índice pedidos, do meta (D93)."""
    m = meta(caso)
    pedido = m.get("parametros_busca") or {}
    consulta = pedido.get("consulta") or {}
    url = OLX + pedido["caminho"] if "caminho" in pedido else URL_SEM_META
    if consulta:
        url += "?" + urlencode(consulta)
    spec = load_spec(caminho_spec("olx-imoveis"))
    assert spec.pagination is not None
    paginacao = spec.pagination.model_copy(update={"start": m.get("pagina_pedida", 1)})
    return BuscaMontada(url=url, pagination=paginacao)


def rodar(caso: str, spec: Path | None = None) -> RunResult:
    """``spec``: outra spec no lugar da da OLX (para desligar uma camada)."""
    busca = busca_da_fixture(caso)
    pipeline = Pipeline(
        load_spec(spec or caminho_spec("olx-imoveis")),
        FakeFetcher({busca.url: FIXTURES / caso / "page.html"}),
        lambda: RELOGIO,
        posprocessadores=POSPROCESSADORES,
        vertical=load_vertical(caminho_vertical()),
    )
    return asyncio.run(pipeline.run_buscas([busca], max_pages=1))


@pytest.mark.parametrize("caso", CASOS)
def test_golden_imoveis(caso: str) -> None:
    resultado = rodar(caso)
    texto = "".join(dumps_line(item) + "\n" for item in resultado.itens)
    esperado = FIXTURES / caso / "expected_imoveis.jsonl"
    if os.environ.get("UPDATE_GOLDEN") == "1":
        esperado.write_text(texto, encoding="utf-8", newline="\n")
    assert esperado.exists(), "sem golden: rode com UPDATE_GOLDEN=1"
    assert texto == esperado.read_text(encoding="utf-8")
    if caso not in REDIRECIONADAS:
        assert resultado.erros == []
    assert resultado.erros_schema == {}
    assert not any(k.startswith("pos") for k in resultado.descartados_por_motivo)


# ------------------------------------------------ lote da verificação de 2026-12-10 (D87 a D93)


def test_lancamentos_nao_viram_aluguel() -> None:
    """D87: nenhum injetado na saída; todo item da página de aluguel é aluguel com o prefixo."""
    res = rodar("lancamento_injetado_aluguel")
    injetados = {str(i) for i in meta("lancamento_injetado_aluguel")["ids_injetados"]}
    assert len(res.itens) == 43
    assert not injetados & {i["codigo_na_fonte"] for i in res.itens}
    assert {i["finalidade"] for i in res.itens} == {"aluguel"}
    brutos = {i["atributos"].get("tipo_imovel_bruto") for i in res.itens}
    assert all(b is None or b.startswith("Aluguel") for b in brutos)


def test_terreno_e_venda() -> None:
    """D92: categoria 1100 é venda; o preço vai para ``preco_venda_cent``."""
    res = rodar("terrenos_pagina_completa")
    assert len(res.itens) == 43
    for i in res.itens:
        assert (i["finalidade"], i["atributos"]["tipo_imovel"]) == ("venda", "terreno")
        assert (i["preco_aluguel_cent"], i["total_mensal_cent"]) == (None, None)
        assert i["atributos"]["categoria_id"] == "1100"
    assert any(i["preco_venda_cent"] is not None for i in res.itens)


def test_comercio_fica_sem_finalidade() -> None:
    """D92: 1120 continua sem mapeamento: finalidade e preços nulos."""
    res = rodar("comercio_pagina_completa")
    assert len(res.itens) == 43
    for i in res.itens:
        assert i["finalidade"] is None
        assert (i["preco_venda_cent"], i["preco_aluguel_cent"]) == (None, None)


@pytest.fixture
def sem_exclude(tmp_path: Path) -> Path:
    """A spec da OLX sem o bloco ``extract.exclude`` (só a camada 2 fica ligada)."""
    texto = caminho_spec("olx-imoveis").read_text(encoding="utf-8")
    inicio = texto.index("  exclude:\n")
    fim = texto.index("  # D35: totalOfAds")
    destino = tmp_path / "olx-sem-exclude.yaml"
    destino.write_text(texto[:inicio] + texto[fim:], encoding="utf-8")
    assert load_spec(destino).extract.exclude == []
    return destino


@pytest.mark.parametrize(
    ("caso", "motivo"),
    [
        ("lancamento_injetado_aluguel", "pos:finalidade_conflitante"),
        ("terrenos_pagina_completa", "pos:tipo_conflitante"),
    ],
)
def test_sem_a_camada_1_a_camada_2_tira_os_injetados(
    caso: str, motivo: str, sem_exclude: Path
) -> None:
    """D88: sem a regra da spec, as invariantes da vertical descartam os 7 injetados, e só eles."""
    res = rodar(caso, sem_exclude)
    assert {k: v for k, v in res.descartados_por_motivo.items() if k != "sem:listId"} == {motivo: 7}
    assert res.itens == rodar(caso).itens


def test_sem_a_camada_1_o_comercio_deixa_passar_os_injetados(sem_exclude: Path) -> None:
    """Na categoria sem finalidade (1120), a camada 2 não confere o prefixo: só a 1 os tira."""
    res = rodar("comercio_pagina_completa", sem_exclude)
    injetados = {str(i) for i in meta("comercio_pagina_completa")["ids_injetados"]}
    assert len(res.itens) == 50
    assert injetados <= {i["codigo_na_fonte"] for i in res.itens}
