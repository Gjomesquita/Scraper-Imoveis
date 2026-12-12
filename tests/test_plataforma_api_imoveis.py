"""Issue 28 do ``05``: ``/verticais/imoveis/schema`` com a vertical instalada de verdade.

Fica na raiz porque cruza pacotes (a plataforma não importa a vertical, D55). O schema servido
é o ``model_json_schema()`` do ``ParamsImoveis`` (D112 item 5), e o servidor aceita e recusa os
mesmos parâmetros ao criar um monitoramento (D112 item 8). As dicas ``x-ui`` (D114 item 3) são
conferidas contra a validação: o que o formulário oferece o servidor aceita, e o que a dica
restringe o servidor recusa. Sem rede: nada roda (a busca avulsa usa um agendador com a busca
falsa).

D120 item 5: parâmetros cujas buscas x páginas passam de ``max_requests_per_run`` da spec da
OLX (18, 3 páginas por busca) são recusados com 422 ao criar, ao alterar e na busca avulsa.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Iterator, Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from scraper_imoveis import ParamsImoveis
from scraper_imoveis.params import TIPOS_ACEITOS, UFS
from scraper_platform.agendador import Agendador
from scraper_platform.api import Recursos, create_app
from scraper_platform.catalogo_motor import sincronizar_catalogo_da_vertical
from scraper_platform.config import Config
from scraper_platform.db import abrir, migrar

T0 = datetime(2026, 12, 7, 12, 0, 0, tzinfo=UTC)
TOKEN = "i" * 40
#: Uma cidade (D120 item 1).
SP = [{"uf": "SP", "nome": "Santos"}]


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
    assert set(schema["required"]) == {"finalidade", "cidades"}
    verticais = cliente.get("/verticais").json()
    assert [(v["slug"], [f["slug"] for f in v["fontes"]]) for v in verticais] == [
        ("imoveis", ["olx-imoveis"])
    ]


@pytest.mark.parametrize(
    ("parametros", "status"),
    [
        (
            {
                "finalidade": "aluguel",
                "cidades": [{"uf": "sp", "nome": "Santos"}, {"uf": "SP", "nome": "Guarujá"}],
            },
            201,
        ),
        ({"finalidade": "aluguel", "cidades": SP, "uf": "SP"}, 422),  # D120: sem ``uf``
        ({"finalidade": "aluguel", "cidades": ["Santos"]}, 422),  # D120: objetos {uf, nome}
        ({"finalidade": "aluguel", "cidades": []}, 422),  # D120: ao menos uma
        ({"finalidade": "aluguel", "cidades": [*SP, *SP]}, 422),  # D120: par repetido
        ({"finalidade": "aluguel", "cidades": SP, "cidade": "Santos"}, 422),
        ({"finalidade": "venda", "cidades": SP, "tipos": ["terreno"]}, 201),
        ({"finalidade": "aluguel"}, 422),  # falta cidades
        ({"finalidade": "compra", "cidades": SP}, 422),
        ({"finalidade": "aluguel", "cidades": [{"uf": "XX", "nome": "X"}]}, 422),
        ({"finalidade": "aluguel", "cidades": SP, "tipos": ["terreno"]}, 422),  # D92
        ({"finalidade": "aluguel", "cidades": SP, "modelo": "x"}, 422),  # chave desconhecida
        ({"finalidade": "aluguel", "cidades": SP, "tipos": ["comercial"]}, 422),  # D79, D92
        ({"finalidade": "venda", "cidades": SP, "tipos": ["outro"]}, 422),  # D85
        ({"finalidade": "aluguel", "cidades": SP, "preco_min_cent": 150.5}, 422),  # centavos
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
        # Gravado já validado: a UF sai em maiúsculas (D77, D120 item 1).
        assert {c["uf"] for c in r.json()["parametros"]["cidades"]} == {"SP"}


def _cria(cliente: TestClient, parametros: dict[str, Any]) -> int:
    corpo = {"vertical": "imoveis", "titulo": "Busca", "frequencia_min": 60}
    return cliente.post("/monitoramentos", json={**corpo, "parametros": parametros}).status_code


def _valores(propriedade: dict[str, Any]) -> list[Any]:
    return [o["valor"] for o in propriedade["x-ui"]["opcoes"]]


def test_schema_traz_as_dicas_de_interface(cliente: TestClient) -> None:
    """D114 item 3: rótulos em português, tipos efetivos, centavos e municípios."""
    schema = cliente.get("/verticais/imoveis/schema").json()
    props = schema["properties"]
    # Rótulos: nenhum título automático do Pydantic (``Preco Min Cent``) sobra.
    for nome, prop in props.items():
        if "_" in nome:
            assert prop["title"] != nome.replace("_", " ").title(), nome
    assert schema["title"] != "ParamsImoveis"
    assert "uf" not in props  # D120 item 1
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
    # D120 item 6: ``municipio`` numa ``array`` de objetos {uf, nome}, sem ``uf_campo``.
    assert props["cidades"]["type"] == "array"
    assert props["cidades"]["minItems"] == 1
    assert props["cidades"]["x-ui"] == {"widget": "municipio"}
    item = schema["$defs"][props["cidades"]["items"]["$ref"].removeprefix("#/$defs/")]
    assert set(item["properties"]) == set(item["required"]) == {"uf", "nome"}
    assert item["additionalProperties"] is False
    # Terreno só com venda (D92), como dica na opção.
    so_com = {o["valor"]: o.get("so_com") for o in props["tipos"]["x-ui"]["opcoes"]}
    assert so_com == {"apartamento": None, "casa": None, "terreno": {"finalidade": "venda"}}


def test_opcoes_das_dicas_batem_com_a_validacao(cliente: TestClient) -> None:
    """Cada combinação que o formulário oferece passa; a que ``so_com`` restringe é 422."""
    props = cliente.get("/verticais/imoveis/schema").json()["properties"]
    assert len(UFS) == 27
    for uf in sorted(UFS):
        assert _cria(cliente, {"finalidade": "aluguel", "cidades": [{"uf": uf, "nome": "X"}]}) == (
            201
        ), uf
    for finalidade in _valores(props["finalidade"]):
        for opcao in props["tipos"]["x-ui"]["opcoes"]:
            parametros = {"finalidade": finalidade, "cidades": SP, "tipos": [opcao["valor"]]}
            vale = all(parametros[k] == v for k, v in (opcao.get("so_com") or {}).items())
            assert _cria(cliente, parametros) == (201 if vale else 422), parametros


# ---------------------------------------------------------------- orçamento por execução (D120)


def _cidades(*ufs: str) -> list[dict[str, str]]:
    return [{"uf": uf, "nome": f"Cidade {uf}"} for uf in ufs]


TRES_TIPOS = ["apartamento", "casa", "terreno"]

#: (parâmetros, cabe): buscas x 3 páginas contra o teto de 18 da spec da OLX (D120 item 4).
ORCAMENTO = [
    ({"finalidade": "venda", "cidades": _cidades("SP"), "tipos": TRES_TIPOS}, True),  # 9
    ({"finalidade": "venda", "cidades": _cidades("SP", "RJ"), "tipos": TRES_TIPOS}, True),  # 18
    (
        {
            "finalidade": "venda",
            "cidades": _cidades("SP", "RJ", "MG"),
            "tipos": ["casa", "terreno"],
        },
        True,
    ),  # 18
    ({"finalidade": "aluguel", "cidades": _cidades(*sorted(UFS)[:6])}, True),  # 6 UFs x 3 = 18
    ({"finalidade": "aluguel", "cidades": _cidades(*sorted(UFS)[:7])}, False),  # 21
    (
        {"finalidade": "venda", "cidades": _cidades("SP", "RJ", "MG"), "tipos": TRES_TIPOS},
        False,
    ),  # 27
]


def _recusa_por_orcamento(r: Any) -> None:
    assert r.status_code == 422, r.text
    assert "D120" in r.json()["detail"]
    assert "mais de um monitoramento" in r.json()["detail"]


@pytest.mark.parametrize(("parametros", "cabe"), ORCAMENTO)
def test_criar_recusa_o_que_passa_do_orcamento(
    cliente: TestClient, parametros: dict[str, Any], cabe: bool
) -> None:
    corpo = {"vertical": "imoveis", "titulo": "Busca", "frequencia_min": 60}
    r = cliente.post("/monitoramentos", json={**corpo, "parametros": parametros})
    if cabe:
        assert r.status_code == 201, r.text
    else:
        _recusa_por_orcamento(r)
        assert cliente.get("/monitoramentos").json() == []


@pytest.mark.parametrize(("parametros", "cabe"), ORCAMENTO)
def test_alterar_recusa_o_que_passa_do_orcamento(
    cliente: TestClient, parametros: dict[str, Any], cabe: bool
) -> None:
    corpo = {"vertical": "imoveis", "titulo": "Busca", "frequencia_min": 60}
    original = {"finalidade": "venda", "cidades": SP}
    criado = cliente.post("/monitoramentos", json={**corpo, "parametros": original}).json()
    r = cliente.patch(f"/monitoramentos/{criado['id']}", json={"parametros": parametros})
    if cabe:
        assert r.status_code == 200, r.text
    else:
        _recusa_por_orcamento(r)
        atual = cliente.get(f"/monitoramentos/{criado['id']}").json()
        assert atual["parametros"] == criado["parametros"]


class _EscalonadorFalso:
    def add_job(self, func: Callable[..., Any], trigger: Any, **opcoes: Any) -> None:
        pass

    def remove_job(self, job_id: str) -> None:
        pass


@pytest.mark.parametrize(("parametros", "cabe"), ORCAMENTO)
def test_busca_avulsa_recusa_o_que_passa_do_orcamento(
    conn: sqlite3.Connection, tmp_path: Path, parametros: dict[str, Any], cabe: bool
) -> None:
    chamadas: list[Mapping[str, Any]] = []

    async def buscar(
        conn: sqlite3.Connection, vertical: str, params: Mapping[str, Any], **kw: Any
    ) -> list[Any]:
        chamadas.append(params)
        return []

    agendador = Agendador(conn, _EscalonadorFalso(), agora=lambda: T0, buscar=buscar)
    app = create_app(
        Config(db_path=tmp_path / "api.db", api_token=TOKEN),
        recursos=Recursos(conn, agendador, agora=lambda: T0),
    )
    with TestClient(app, headers={"Authorization": f"Bearer {TOKEN}"}) as c:
        r = c.post("/busca", json={"vertical": "imoveis", "parametros": parametros})
    if cabe:
        assert r.status_code == 200, r.text
        assert len(chamadas) == 1
    else:
        _recusa_por_orcamento(r)
        assert chamadas == []
