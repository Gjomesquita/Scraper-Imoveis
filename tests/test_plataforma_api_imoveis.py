"""Issue 28 do ``05``: ``/verticais/imoveis/schema`` com a vertical instalada de verdade.

Fica na raiz porque cruza pacotes (a plataforma não importa a vertical, D55). O schema servido
é o ``model_json_schema()`` do ``ParamsImoveis`` (D112 item 5), e o servidor aceita e recusa os
mesmos parâmetros ao criar um monitoramento (D112 item 8). As dicas ``x-ui`` (D114 item 3) são
conferidas contra a validação: o que o formulário oferece o servidor aceita, e o que a dica
restringe o servidor recusa. Sem rede e sem agendador: nada roda.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from scraper_imoveis import ParamsImoveis
from scraper_imoveis.params import TIPOS_ACEITOS, UFS
from scraper_platform.api import Recursos, create_app
from scraper_platform.catalogo_motor import sincronizar_catalogo_da_vertical
from scraper_platform.config import Config
from scraper_platform.db import abrir, migrar

T0 = datetime(2026, 12, 7, 12, 0, 0, tzinfo=UTC)
TOKEN = "i" * 40


@pytest.fixture
def conn(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    c = abrir(tmp_path / "api.db")
    migrar(c, agora=T0)
    sincronizar_catalogo_da_vertical(c, "imoveis", agora=T0)
    yield c
    c.close()


@pytest.fixture
def cliente(conn: sqlite3.Connection, tmp_path: Path) -> Iterator[TestClient]:
    app = create_app(
        Config(db_path=tmp_path / "api.db", api_token=TOKEN),
        recursos=Recursos(conn, agora=lambda: T0),
    )
    with TestClient(app, headers={"Authorization": f"Bearer {TOKEN}"}) as c:
        yield c


def test_schema_de_imoveis_e_o_do_modelo(cliente: TestClient) -> None:
    r = cliente.get("/verticais/imoveis/schema")
    assert r.status_code == 200
    schema = r.json()
    assert schema == ParamsImoveis.model_json_schema()
    assert set(schema["required"]) == {"finalidade", "uf"}
    verticais = cliente.get("/verticais").json()
    assert [(v["slug"], [f["slug"] for f in v["fontes"]]) for v in verticais] == [
        ("imoveis", ["olx-imoveis"])
    ]


@pytest.mark.parametrize(
    ("parametros", "status"),
    [
        ({"finalidade": "aluguel", "uf": "sp", "cidades": ["Santos", "Guarujá"]}, 201),
        ({"finalidade": "aluguel", "uf": "SP", "cidade": "Santos"}, 422),  # D119: só ``cidades``
        ({"finalidade": "aluguel", "uf": "SP", "cidades": "Santos"}, 422),  # D119: lista
        ({"finalidade": "venda", "uf": "SP", "tipos": ["terreno"]}, 201),
        ({"finalidade": "aluguel"}, 422),  # falta uf
        ({"finalidade": "compra", "uf": "SP"}, 422),
        ({"finalidade": "aluguel", "uf": "XX"}, 422),
        ({"finalidade": "aluguel", "uf": "SP", "tipos": ["terreno"]}, 422),  # D92
        ({"finalidade": "aluguel", "uf": "SP", "modelo": "x"}, 422),  # chave desconhecida
        ({"finalidade": "aluguel", "uf": "SP", "tipos": ["comercial"]}, 422),  # D79, D92
        ({"finalidade": "venda", "uf": "SP", "tipos": ["outro"]}, 422),  # D85
        ({"finalidade": "aluguel", "uf": "SP", "preco_min_cent": 150.5}, 422),  # centavos
    ],
)
def test_servidor_aceita_o_que_o_schema_descreve(
    cliente: TestClient, parametros: dict[str, object], status: int
) -> None:
    r = cliente.post(
        "/monitoramentos",
        json={
            "vertical": "imoveis",
            "titulo": "Busca",
            "frequencia_min": 60,
            "parametros": parametros,
        },
    )
    assert r.status_code == status, r.text
    if status == 201:
        # Gravado já validado: a UF sai em maiúsculas (D77).
        assert r.json()["parametros"]["uf"] == "SP"


def _cria(cliente: TestClient, parametros: dict[str, Any]) -> int:
    corpo = {"vertical": "imoveis", "titulo": "Busca", "frequencia_min": 60}
    return cliente.post("/monitoramentos", json={**corpo, "parametros": parametros}).status_code


def _valores(propriedade: dict[str, Any]) -> list[Any]:
    return [o["valor"] for o in propriedade["x-ui"]["opcoes"]]


def test_schema_traz_as_dicas_de_interface(cliente: TestClient) -> None:
    """D114 item 3: rótulos em português, UFs, tipos efetivos, centavos e municípios."""
    schema = cliente.get("/verticais/imoveis/schema").json()
    props = schema["properties"]
    # Rótulos: nenhum título automático do Pydantic (``Preco Min Cent``) sobra.
    for nome, prop in props.items():
        if "_" in nome:
            assert prop["title"] != nome.replace("_", " ").title(), nome
    assert schema["title"] != "ParamsImoveis"
    assert props["uf"]["title"] == "UF"
    # Escolha simples entre as 27 UFs (D115 item 5).
    assert props["uf"]["type"] == "string"
    assert _valores(props["uf"]) == sorted(UFS) and len(UFS) == 27
    # Só os tipos aceitos (o enum do schema ainda lista ``comercial`` e ``outro``).
    assert props["tipos"]["type"] == "array"
    assert _valores(props["tipos"]) == list(TIPOS_ACEITOS)
    assert set(props["tipos"]["items"]["enum"]) > set(TIPOS_ACEITOS)
    assert _valores(props["finalidade"]) == props["finalidade"]["enum"]
    rotulos = {o["valor"]: o["rotulo"] for o in props["finalidade"]["x-ui"]["opcoes"]}
    assert rotulos == {"venda": "Compra", "aluguel": "Aluguel"}  # D77
    # Centavos em todo ``*_cent`` e só neles.
    com_unidade = {n for n, p in props.items() if "unidade" in p.get("x-ui", {})}
    assert com_unidade == {n for n in props if n.endswith("_cent")}
    assert all(props[n]["x-ui"]["unidade"] == "centavos" for n in com_unidade)
    # D119 item 3: ``municipio`` numa ``array`` é escolha múltipla.
    assert props["cidades"]["type"] == "array"
    assert props["cidades"]["x-ui"] == {"widget": "municipio", "uf_campo": "uf"}
    # Terreno só com venda (D92), como dica na opção.
    so_com = {o["valor"]: o.get("so_com") for o in props["tipos"]["x-ui"]["opcoes"]}
    assert so_com == {"apartamento": None, "casa": None, "terreno": {"finalidade": "venda"}}


def test_opcoes_das_dicas_batem_com_a_validacao(cliente: TestClient) -> None:
    """Cada combinação que o formulário oferece passa; a que ``so_com`` restringe é 422."""
    props = cliente.get("/verticais/imoveis/schema").json()["properties"]
    for uf in _valores(props["uf"]):
        assert _cria(cliente, {"finalidade": "aluguel", "uf": uf}) == 201, uf
    for finalidade in _valores(props["finalidade"]):
        for opcao in props["tipos"]["x-ui"]["opcoes"]:
            parametros = {"finalidade": finalidade, "uf": "SP", "tipos": [opcao["valor"]]}
            vale = all(parametros[k] == v for k, v in (opcao.get("so_com") or {}).items())
            assert _cria(cliente, parametros) == (201 if vale else 422), parametros
