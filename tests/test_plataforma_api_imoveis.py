"""Issue 28 do ``05``: ``/verticais/imoveis/schema`` com a vertical instalada de verdade.

Fica na raiz porque cruza pacotes (a plataforma não importa a vertical, D55). O schema servido
é o ``model_json_schema()`` do ``ParamsImoveis`` (D112 item 5), e o servidor aceita e recusa os
mesmos parâmetros ao criar um monitoramento (D112 item 8). Sem rede e sem agendador: nada roda.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from scraper_imoveis import ParamsImoveis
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
        ({"finalidade": "aluguel", "uf": "sp", "cidade": "Santos"}, 201),
        ({"finalidade": "venda", "uf": "SP", "tipos": ["terreno"]}, 201),
        ({"finalidade": "aluguel"}, 422),  # falta uf
        ({"finalidade": "compra", "uf": "SP"}, 422),
        ({"finalidade": "aluguel", "uf": "XX"}, 422),
        ({"finalidade": "aluguel", "uf": "SP", "tipos": ["terreno"]}, 422),  # D92
        ({"finalidade": "aluguel", "uf": "SP", "modelo": "x"}, 422),  # chave desconhecida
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
