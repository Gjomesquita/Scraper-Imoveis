"""Modelo de parâmetros de busca da vertical de imóveis (D77, D78, D79).

Valida pelo mesmo caminho do CLI: ``valida_params`` do engine com o modelo registrado.
"""

from __future__ import annotations

from typing import Any

import pytest
import scraper_imoveis
from scraper_engine import ParamsError, valida_params
from scraper_imoveis import ParamsImoveis


def valida(**params: Any) -> dict[str, Any]:
    return valida_params(ParamsImoveis, params)


def test_vertical_registra_o_modelo() -> None:
    assert scraper_imoveis.VERTICAL.modelo_params is ParamsImoveis


def test_minimo_e_finalidade_e_uf() -> None:
    assert valida(finalidade="venda", uf="SP") == {
        "finalidade": "venda",
        "uf": "SP",
        "tipos": [],
        "cidades": [],
        "bairros": [],
    }


def test_completo_sai_como_json_sem_nulos() -> None:
    validado = valida(
        finalidade="aluguel",
        uf=" rj ",
        tipos=["apartamento", "casa"],
        cidades=[" Niterói ", "São Gonçalo"],
        bairros=["Icaraí", "Centro"],
        preco_min_cent=150000,
        preco_max_cent=400000,
        quartos_min=2,
        area_min_m2=45,
        vagas_min=1,
    )
    assert validado == {
        "finalidade": "aluguel",
        "uf": "RJ",
        "tipos": ["apartamento", "casa"],
        "cidades": ["Niterói", "São Gonçalo"],
        "bairros": ["Icaraí", "Centro"],
        "preco_min_cent": 150000,
        "preco_max_cent": 400000,
        "quartos_min": 2,
        "area_min_m2": 45.0,
        "vagas_min": 1,
    }


def test_nulos_valem_como_ausentes() -> None:
    assert valida(finalidade="venda", uf="SP", quartos_min=None, preco_max_cent=None) == valida(
        finalidade="venda", uf="SP"
    )


@pytest.mark.parametrize(
    ("params", "trecho"),
    [
        ({"uf": "SP"}, "finalidade"),
        ({"finalidade": "venda"}, "uf"),
        ({"finalidade": "compra", "uf": "SP"}, "finalidade"),
        ({"finalidade": "venda", "uf": "S"}, "duas letras"),
        ({"finalidade": "venda", "uf": "SPX"}, "duas letras"),
        ({"finalidade": "venda", "uf": "S1"}, "duas letras"),
        ({"finalidade": "venda", "uf": 35}, "uf"),
        ({"finalidade": "venda", "uf": "SP", "tipos": ["loja"]}, "tipos"),
        ({"finalidade": "venda", "uf": "SP", "tipos": "apartamento"}, "tipos"),
        ({"finalidade": "venda", "uf": "SP", "cidades": ["  "]}, "cidades"),
        ({"finalidade": "venda", "uf": "SP", "cidades": ["Santos", ""]}, "cidades"),
        ({"finalidade": "venda", "uf": "SP", "cidades": "Santos"}, "cidades"),
        ({"finalidade": "venda", "uf": "SP", "cidades": [35]}, "cidades"),
        ({"finalidade": "venda", "uf": "SP", "cidade": "Santos"}, "cidade"),
        ({"finalidade": "venda", "uf": "SP", "bairros": [""]}, "bairros"),
        ({"finalidade": "venda", "uf": "SP", "desconhecido": 1}, "desconhecido"),
        ({"finalidade": "venda", "uf": "SP", "preco_min_cent": -1}, "preco_min_cent"),
        ({"finalidade": "venda", "uf": "SP", "quartos_min": -1}, "quartos_min"),
        ({"finalidade": "venda", "uf": "SP", "vagas_min": 1.5}, "vagas_min"),
        ({"finalidade": "venda", "uf": "SP", "area_min_m2": -0.5}, "area_min_m2"),
    ],
)
def test_parametros_invalidos(params: dict[str, Any], trecho: str) -> None:
    with pytest.raises(ParamsError, match=trecho):
        valida_params(ParamsImoveis, params)


@pytest.mark.parametrize("tipos", [["comercial"], ["apartamento", "comercial"]])
def test_comercial_e_recusado_com_mensagem_clara(tipos: list[str]) -> None:
    """D79, D92: comércio fica de fora até decisão nova; erro de uso, não busca vazia."""
    with pytest.raises(ParamsError, match=r"comercial ainda não é aceito na busca.*D92"):
        valida(finalidade="aluguel", uf="SP", tipos=tipos)


@pytest.mark.parametrize("tipos", [["terreno"], ["casa", "terreno"]])
def test_terreno_e_aceito_com_venda(tipos: list[str]) -> None:
    """D92: terreno volta a ser aceito na busca, sempre como venda."""
    assert valida(finalidade="venda", uf="SP", tipos=tipos)["tipos"] == tipos


def test_terreno_com_aluguel_e_recusado() -> None:
    """D92: o modelo recusa ``terreno`` com ``finalidade: aluguel``."""
    with pytest.raises(ParamsError, match=r"terreno só existe com finalidade venda \(D92\)"):
        valida(finalidade="aluguel", uf="SP", tipos=["apartamento", "terreno"])


@pytest.mark.parametrize(
    "valor", ["150000", 1500.0, 1500.5, True], ids=["texto", "float", "fracao", "bool"]
)
def test_centavos_sao_inteiros_estritos(valor: Any) -> None:
    """D36: dinheiro em centavos inteiros; texto, float e booleano não são convertidos."""
    with pytest.raises(ParamsError, match="preco_max_cent"):
        valida(finalidade="aluguel", uf="SP", preco_max_cent=valor)


def test_faixa_de_preco_invertida_e_recusada() -> None:
    with pytest.raises(ParamsError, match="maior que preco_max_cent"):
        valida(finalidade="aluguel", uf="SP", preco_min_cent=400001, preco_max_cent=400000)
    assert (
        valida(finalidade="aluguel", uf="SP", preco_min_cent=1, preco_max_cent=1)["preco_min_cent"]
        == 1
    )


def test_contagens_aceitam_zero_e_area_aceita_fracao() -> None:
    validado = valida(finalidade="venda", uf="SP", quartos_min=0, vagas_min=0, area_min_m2=30.5)
    assert (validado["quartos_min"], validado["vagas_min"], validado["area_min_m2"]) == (0, 0, 30.5)


def test_cidades_aceita_varias_e_lista_vazia() -> None:
    """D119: ``cidades`` é lista opcional de municípios da UF; vazia não filtra."""
    assert valida(finalidade="venda", uf="SP", cidades=[])["cidades"] == []
    assert valida(finalidade="venda", uf="SP", cidades=["Santos", " Guarujá "])["cidades"] == [
        "Santos",
        "Guarujá",
    ]


def test_schema_de_cidades_e_lista_com_widget_de_municipio() -> None:
    """D119 item 3 (ajusta a D116): ``municipio`` numa ``array`` é escolha múltipla."""
    props = ParamsImoveis.model_json_schema()["properties"]
    assert "cidade" not in props
    assert props["cidades"]["type"] == "array"
    assert props["cidades"]["items"]["type"] == "string"
    assert props["cidades"]["x-ui"] == {"widget": "municipio", "uf_campo": "uf"}
    assert list(props)[0] == "finalidade"
