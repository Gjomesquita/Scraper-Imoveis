"""Vertical de imóveis de ponta a ponta: spec da OLX + pós-processadores + ``vertical.yaml``.

Os testes de carga usam só ``load_spec``/``load_vertical``. Os de pipeline dependem do
``Pipeline`` novo do engine (``posprocessadores``, ``vertical``, ``params``) e são pulados
enquanto ele não existir.
"""

from __future__ import annotations

import asyncio
import inspect
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
import scraper_engine
from scraper_engine import FakeFetcher, Pipeline, load_spec

if not hasattr(scraper_engine, "load_vertical"):
    pytest.skip("scraper_engine sem load_vertical", allow_module_level=True)

from scraper_engine import load_vertical
from scraper_imoveis.postprocess import (
    CAMPOS_SEM_COLUNA,
    POSPROCESSADORES,
    caminho_spec,
    caminho_vertical,
)

FIXTURES = Path(__file__).parent / "fixtures" / "olx"
CASOS = sorted(p.name for p in FIXTURES.iterdir() if p.is_dir())
RELOGIO = datetime(2026, 12, 7, 12, 0, 0, tzinfo=UTC)
URL = "https://fixture.invalid/pagina"
#: Fixtures cuja página nunca vira resultado: o canônico não confere com o pedido (D90).
REDIRECIONADAS = {"fallback_slug_inexistente"}
CRIADOS_PELO_POS = {"finalidade", "preco_venda_cent", "preco_aluguel_cent", "total_mensal_cent"}

pipeline_novo = pytest.mark.skipif(
    "posprocessadores" not in inspect.signature(Pipeline).parameters,
    reason="Pipeline do engine ainda sem posprocessadores/vertical/params",
)


def test_vertical_e_spec_carregam() -> None:
    vertical = load_vertical(caminho_vertical())
    spec = load_spec(caminho_spec("olx-imoveis"))
    assert vertical.vertical == spec.vertical == "imoveis"
    assert spec.extract.total_key == "totalOfAds"
    assert spec.extract.page_size_key == "pageSize"
    assert caminho_spec("olx-imoveis.yaml") == caminho_spec("olx-imoveis")


def test_vertical_declara_exatamente_o_item_final() -> None:
    """Campos da spec menos ``preco`` e os sem coluna, mais os criados pelo pós = ``campos``."""
    vertical = load_vertical(caminho_vertical())
    spec = load_spec(caminho_spec("olx-imoveis"))
    sem_coluna = set(CAMPOS_SEM_COLUNA)
    assert sem_coluna <= set(spec.fields)
    assert set(vertical.campos) == (set(spec.fields) - {"preco"} - sem_coluna) | CRIADOS_PELO_POS
    assert spec.attributes is not None
    da_spec = {m.field for m in spec.attributes.map.values()}
    da_spec |= {m.raw_field for m in spec.attributes.map.values() if m.raw_field}
    assert set(vertical.atributos) == da_spec | sem_coluna


def url_da_fixture(caso: str) -> str:
    """URL pedida registrada no meta (D93), para o ``canonicalUrl`` conferir (D90); as
    fixtures sem ``canonicalUrl`` no payload não são conferidas e usam ``URL``."""
    meta = json.loads((FIXTURES / caso / "page.meta.json").read_text(encoding="utf-8"))
    caminho = (meta.get("parametros_busca") or {}).get("caminho")
    return URL if caminho is None else f"https://www.olx.com.br{caminho}"


def rodar(caso: str, params: dict[str, Any] | None = None) -> Any:
    url = url_da_fixture(caso)
    pipeline = Pipeline(
        load_spec(caminho_spec("olx-imoveis")),
        FakeFetcher({url: FIXTURES / caso / "page.html"}),
        lambda: RELOGIO,
        posprocessadores=POSPROCESSADORES,
        vertical=load_vertical(caminho_vertical()),
        params=params,
    )
    return asyncio.run(pipeline.run(url))


@pipeline_novo
@pytest.mark.parametrize("caso", [c for c in CASOS if c not in REDIRECIONADAS])
def test_fixtures_respeitam_o_schema_da_vertical(caso: str) -> None:
    res = rodar(caso)
    assert res.erros == []
    assert res.erros_schema == {}
    assert not any(m.startswith("pos:") for m in res.descartados_por_motivo)
    for i in res.itens:
        assert "preco" not in i
        if i["finalidade"] == "aluguel":
            esperado = (
                i["preco_aluguel_cent"]
                + (i["atributos"].get("condominio_cent") or 0)
                + (i["atributos"].get("iptu_cent") or 0)
            )
            assert i["total_mensal_cent"] == esperado
        else:
            assert i["total_mensal_cent"] is None


@pipeline_novo
def test_finalidade_por_categoria_ignora_o_titulo() -> None:
    res = rodar("finalidade_por_categoria")
    por_finalidade = {i["atributos"]["categoria_id"]: i["finalidade"] for i in res.itens}
    assert por_finalidade == {"1001": "venda", "1002": "aluguel"}
    assert sum(i["preco_venda_cent"] is not None for i in res.itens) == 3
    assert sum(i["preco_aluguel_cent"] is not None for i in res.itens) == 3


@pipeline_novo
def test_condominio_zero_entra_como_zero() -> None:
    res = rodar("condominio_zero")
    zeros = [i for i in res.itens if i["atributos"].get("condominio_cent") == 0]
    assert len(zeros) == 5
    for i in (z for z in zeros if z["finalidade"] == "aluguel"):
        esperado = i["preco_aluguel_cent"] + (i["atributos"].get("iptu_cent") or 0)
        assert i["total_mensal_cent"] == esperado


@pipeline_novo
def test_filtro_de_cidade_e_finalidade_na_pagina_completa() -> None:
    cidades = [{"uf": "SP", "nome": "sao paulo"}]  # D120 item 1
    res = rodar("aluguel_pagina_completa", {"cidades": cidades, "finalidade": "aluguel"})
    descartes = {k: v for k, v in res.descartados_por_motivo.items() if k.startswith("pos:")}
    assert set(descartes) <= {"pos:cidade_diferente", "pos:sem_cidade"}
    assert len(res.itens) + sum(descartes.values()) == 50
    assert res.itens
    assert all((i["uf"], i["cidade"]) == ("SP", "São Paulo") for i in res.itens)


@pipeline_novo
def test_filtro_de_finalidade_descarta_a_pagina_de_venda() -> None:
    res = rodar("venda_pagina_completa", {"finalidade": "aluguel"})
    assert res.itens == []
    assert res.descartados_por_motivo["pos:finalidade_diferente"] == 50


@pipeline_novo
@pytest.mark.parametrize("caso", ["aluguel_pagina_completa", "venda_pagina_completa"])
def test_meta_de_cobertura_de_area_quartos_vagas(caso: str) -> None:
    """Meta do PRD (plano 05): área, quartos e vagas em pelo menos 90% dos cards."""
    itens = rodar(caso).itens
    for atributo in ("area_m2", "quartos", "vagas"):
        com = sum(i["atributos"].get(atributo) is not None for i in itens)
        assert com / len(itens) >= 0.9, atributo
