"""API HTTP (S8; D111, D112; fatia 8 e issues 26 a 28 do ``05``).

Herméticos: ``create_app`` recebe a conexão do banco temporário e o agendador (ou nenhum);
nada é criado na importação, o escalonador é um falso que nunca dispara, o motor roda com
``FakeFetcher`` e relógio falso, e o ``TestClient`` é usado como gerenciador de contexto (o laço
dele hospeda as execuções em segundo plano).
"""

from __future__ import annotations

import asyncio
import dataclasses
import sqlite3
from collections.abc import Callable, Iterator, Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path
from random import Random
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel, ConfigDict
from scraper_engine import FakeFetcher, VerticalError, VerticalRegistrada
from scraper_platform import cli
from scraper_platform.agendador import Agendador, job_id
from scraper_platform.api import Recursos, create_app
from scraper_platform.config import Config, ConfigError
from scraper_platform.db import abrir, migrar
from scraper_platform.store import (
    ResumoVerificacao,
    SqliteHealthStore,
    definir_fonte_ativa,
)

T0 = datetime(2026, 12, 7, 12, 0, 0, tzinfo=UTC)
TOKEN = "k" * 40
AUTH = {"Authorization": f"Bearer {TOKEN}"}
ORIGEM = "http://front.test:5173"
URL_A = "https://a.example/livros/ficcao"
PAGINA = (
    '<html><body><script>self.__next_f.push([1,"{\\"page\\":{\\"totalBooks\\":1,'
    '\\"books\\":[{\\"bookId\\":1,\\"title\\":\\"Livro 1\\"}]}}"])</script></body></html>'
)
NovoLivros = Callable[..., int]


class ParamsLivros(BaseModel):
    """Modelo de parâmetros de brinquedo (o ``livros`` do conftest não tem modelo)."""

    model_config = ConfigDict(extra="forbid")
    genero: str
    paginas_min: int | None = None


class EscalonadorFalso:
    """Guarda os jobs; nunca dispara."""

    def __init__(self) -> None:
        self.jobs: dict[str, dict[str, Any]] = {}

    def add_job(self, func: Callable[..., Any], trigger: Any, **opcoes: Any) -> None:
        self.jobs[opcoes["id"]] = {"func": func, "trigger": trigger, **opcoes}

    def remove_job(self, job_id: str) -> None:
        if job_id not in self.jobs:
            raise KeyError(job_id)
        del self.jobs[job_id]


class RelogioFalso:
    t = T0.timestamp()

    def agora(self) -> float:
        return self.t

    async def dormir(self, s: float) -> None:
        self.t += s


class ExecutarFalso:
    """Substitui ``executar_monitoramento_async``; segura a execução num ``Event``."""

    def __init__(self) -> None:
        self.chamadas: list[dict[str, Any]] = []
        self.segura = asyncio.Event()

    async def __call__(self, conn: sqlite3.Connection, mon_id: int, **kw: Any) -> ResumoVerificacao:
        self.chamadas.append({"mon": mon_id, **kw})
        await self.segura.wait()
        return ResumoVerificacao(mon_id, "ok", False, 1, 0, 0, 0, 0, 0, 0, 0, 0, {})


@pytest.fixture
def livros_m(livros: VerticalRegistrada) -> VerticalRegistrada:
    return dataclasses.replace(livros, modelo_params=ParamsLivros)


def _resolver(registro: VerticalRegistrada) -> Callable[[str], VerticalRegistrada]:
    """Descoberta de brinquedo: só ``livros`` está "instalada"."""

    def resolve(nome: str) -> VerticalRegistrada:
        if nome != "livros":
            raise VerticalError(f"vertical {nome!r} não instalada")
        return registro

    return resolve


def _config(db: Path, **outros: Any) -> Config:
    return Config(db_path=db, api_token=TOKEN, cors_origins=(ORIGEM,), **outros)


@pytest.fixture
def agendador(conn: sqlite3.Connection, livros_m: VerticalRegistrada) -> Agendador:
    relogio = RelogioFalso()
    return Agendador(
        conn,
        EscalonadorFalso(),
        store=SqliteHealthStore(conn, agora=relogio.agora),
        agora=lambda: T0,
        opcoes_execucao={
            "fetcher": FakeFetcher({URL_A: PAGINA}),
            "vertical": livros_m,
            "clock": lambda: T0,
            "relogio": relogio,
            "rng": Random(1),  # noqa: S311
        },
    )


Cliente = Callable[..., TestClient]


@pytest.fixture
def cliente(
    conn: sqlite3.Connection, caminho_banco: Path, livros_m: VerticalRegistrada
) -> Iterator[Cliente]:
    """Fábrica de ``TestClient`` já com o token; ``agendador=None`` = API sem agendador."""
    abertos: list[TestClient] = []

    def fabrica(
        agendador: Agendador | None = None,
        *,
        vertical: VerticalRegistrada | None = None,
        token: bool = True,
    ) -> TestClient:
        recursos = Recursos(
            conn,
            agendador,
            resolver_vertical=_resolver(vertical or livros_m),
            agora=lambda: T0,
        )
        c = TestClient(create_app(_config(caminho_banco), recursos=recursos))
        c.__enter__()
        abertos.append(c)
        if token:
            c.headers.update(AUTH)
        return c

    yield fabrica
    for c in abertos:
        c.__exit__(None, None, None)


def _corpo(**outros: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "vertical": "livros",
        "titulo": "Ficção",
        "frequencia_min": 60,
        "parametros": {"genero": "ficcao", "paginas_min": None},
        "fontes": ["loja-a"],
    }
    base.update(outros)
    return base


@pytest.fixture
def catalogo_livros(novo_livros: NovoLivros) -> NovoLivros:
    """Sincroniza o catálogo de ``livros`` (pela fixture ``novo_livros``)."""
    return novo_livros


def _drena(c: TestClient, ag: Agendador) -> None:
    """Espera, no laço do cliente, as execuções manuais em segundo plano."""
    assert c.portal is not None
    c.portal.call(ag.aguardar_manuais)


def _conta(conn: sqlite3.Connection, tabela: str) -> int:
    return int(conn.execute(f"SELECT COUNT(*) FROM {tabela}").fetchone()[0])  # noqa: S608


# ---------------------------------------------------------------- token, docs e CORS


def test_health_e_aberto_e_diz_se_ha_agendador(
    cliente: Cliente, agendador: Agendador, catalogo_livros: NovoLivros
) -> None:
    assert cliente(token=False).get("/health").json() == {"status": "ok", "agendador": False}
    r = cliente(agendador, token=False).get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "agendador": True}


def test_401_em_tudo_menos_health(cliente: Cliente, catalogo_livros: NovoLivros) -> None:
    c = cliente(token=False)
    pedidos: set[tuple[str, str]] = {
        ("GET", "/docs"),
        ("GET", "/openapi.json"),
        ("GET", "/redoc"),
        ("GET", "/docs/oauth2-redirect"),
        ("GET", "/nao-existe"),
    }
    # Todas as rotas da aplicação, pelo OpenAPI gerado (o roteador do FastAPI inclui as rotas
    # dos sub-roteadores sob demanda).
    app: FastAPI = c.app  # type: ignore[assignment]
    for caminho, metodos in app.openapi()["paths"].items():
        concreto = caminho.replace("{monitoramento_id}", "1").replace("{slug}", "livros")
        pedidos.update((m.upper(), concreto) for m in metodos)
    assert ("POST", "/busca") in pedidos and ("DELETE", "/monitoramentos/1") in pedidos
    for metodo, caminho in sorted(pedidos):
        if caminho == "/health":
            continue
        for cabecalhos in (
            {},
            {"Authorization": "Bearer errado"},
            {"Authorization": f"Bearer {TOKEN}x"},
            {"Authorization": f"Basic {TOKEN}"},
            {"Authorization": TOKEN},
        ):
            r = c.request(metodo, caminho, headers=cabecalhos)
            assert r.status_code == 401, (metodo, caminho, cabecalhos, r.status_code)
            assert r.headers["www-authenticate"] == "Bearer"
    assert c.get("/health").status_code == 200


def test_docs_e_openapi_com_token(cliente: Cliente) -> None:
    c = cliente()
    assert c.get("/docs").status_code == 200
    spec = c.get("/openapi.json").json()
    for caminho in (
        "/health",
        "/verticais",
        "/verticais/{slug}/schema",
        "/monitoramentos",
        "/monitoramentos/{monitoramento_id}",
        "/monitoramentos/{monitoramento_id}/executar",
        "/monitoramentos/{monitoramento_id}/ofertas",
        "/monitoramentos/{monitoramento_id}/verificacoes",
        "/monitoramentos/{monitoramento_id}/eventos/vistos",
        "/busca",
    ):
        assert caminho in spec["paths"], caminho
    assert spec["components"]["securitySchemes"]["HTTPBearer"]["scheme"] == "bearer"


def test_cors_so_para_as_origens_configuradas(cliente: Cliente) -> None:
    c = cliente()
    preflight = {
        "Access-Control-Request-Method": "GET",
        "Access-Control-Request-Headers": "authorization",
    }
    ok = c.options("/monitoramentos", headers={"Origin": ORIGEM, **preflight})
    assert ok.status_code == 200
    assert ok.headers["access-control-allow-origin"] == ORIGEM
    assert "authorization" in ok.headers["access-control-allow-headers"].lower()
    fora = c.options("/monitoramentos", headers={"Origin": "http://intruso.test", **preflight})
    assert fora.status_code == 400
    assert "access-control-allow-origin" not in fora.headers
    # Pedido simples: a origem permitida recebe o cabeçalho; a outra, não.
    assert (
        c.get("/verticais", headers={"Origin": ORIGEM}).headers["access-control-allow-origin"]
        == ORIGEM
    )
    assert (
        "access-control-allow-origin"
        not in c.get("/verticais", headers={"Origin": "http://intruso.test"}).headers
    )
    # O 401 também leva o cabeçalho para a origem permitida (o front lê o erro).
    sem = cliente(token=False).get("/verticais", headers={"Origin": ORIGEM})
    assert sem.status_code == 401
    assert sem.headers["access-control-allow-origin"] == ORIGEM


def test_create_app_recusa_token_curto(caminho_banco: Path) -> None:
    with pytest.raises(ConfigError, match="mínimo"):
        create_app(Config(db_path=caminho_banco, api_token="curto"))  # noqa: S106
    with pytest.raises(ConfigError, match="gerar-token"):
        create_app(Config(db_path=caminho_banco))


# ---------------------------------------------------------------- verticais


def test_verticais_listam_fontes_e_ativa(
    cliente: Cliente, conn: sqlite3.Connection, catalogo_livros: NovoLivros
) -> None:
    definir_fonte_ativa(conn, "loja-b", False, agora=T0)
    r = cliente().get("/verticais")
    assert r.status_code == 200
    assert r.json() == [
        {
            "slug": "livros",
            "nome": "Livros",
            "fontes": [
                {"slug": "loja-a", "nome": "loja-a", "ativa": True},
                {"slug": "loja-b", "nome": "loja-b", "ativa": False},
            ],
        }
    ]


def test_schema_da_vertical_e_404_sem_modelo(cliente: Cliente, livros: VerticalRegistrada) -> None:
    r = cliente().get("/verticais/livros/schema")
    assert r.status_code == 200
    assert r.json() == ParamsLivros.model_json_schema()
    assert cliente().get("/verticais/outra/schema").status_code == 404
    sem_modelo = cliente(vertical=livros).get("/verticais/livros/schema")
    assert sem_modelo.status_code == 404
    assert "modelo" in sem_modelo.json()["detail"]


# ---------------------------------------------------------------- monitoramentos


def test_crud_de_monitoramento(cliente: Cliente, catalogo_livros: NovoLivros) -> None:
    c = cliente()
    r = c.post("/monitoramentos", json=_corpo())
    assert r.status_code == 201, r.text
    mon = r.json()
    assert mon["vertical"] == "livros" and mon["estado"] == "ativo"
    # Validado pelo modelo da vertical: o nulo sai (D77).
    assert mon["parametros"] == {"genero": "ficcao"}
    assert mon["fontes"] == ["loja-a"]
    assert mon["opcoes"] == {"queda_min_cent": 100, "sumico_apos": 3}
    assert mon["criado_em"] == "2026-12-07T12:00:00Z"
    mid = mon["id"]

    assert c.get(f"/monitoramentos/{mid}").json() == mon
    outro = c.post("/monitoramentos", json=_corpo(titulo="Outro", fontes=[])).json()
    assert outro["fontes"] == []  # todas as fontes da vertical (I10)
    assert [m["id"] for m in c.get("/monitoramentos").json()] == [mid, outro["id"]]
    assert [m["id"] for m in c.get("/monitoramentos?limite=1&deslocamento=1").json()] == [
        outro["id"]
    ]

    r = c.patch(
        f"/monitoramentos/{mid}",
        json={
            "titulo": "Novo título",
            "estado": "pausado",
            "parametros": {"genero": "poesia"},
            "opcoes": {"sumico_apos": 5},
            "fontes": ["loja-a", "loja-b"],
        },
    )
    assert r.status_code == 200, r.text
    alterado = r.json()
    assert (alterado["titulo"], alterado["estado"]) == ("Novo título", "pausado")
    assert alterado["parametros"] == {"genero": "poesia"}
    assert alterado["opcoes"] == {"queda_min_cent": 100, "sumico_apos": 5}
    assert alterado["fontes"] == ["loja-a", "loja-b"]
    # Diário: hora obrigatória; e null limpa a hora ao sair do diário.
    assert (
        c.patch(
            f"/monitoramentos/{mid}", json={"frequencia_min": 1440, "hora_diario_min": 600}
        ).json()["hora_diario_min"]
        == 600
    )
    r = c.patch(f"/monitoramentos/{mid}", json={"frequencia_min": 60, "hora_diario_min": None})
    assert r.json()["hora_diario_min"] is None

    assert c.delete(f"/monitoramentos/{mid}").status_code == 204
    assert c.get(f"/monitoramentos/{mid}").status_code == 404
    assert c.delete(f"/monitoramentos/{mid}").status_code == 404
    assert c.patch(f"/monitoramentos/{mid}", json={"titulo": "x"}).status_code == 404


@pytest.mark.parametrize(
    ("mudanca", "trecho"),
    [
        ({"parametros": {}}, "genero"),  # falta o obrigatório do modelo da vertical
        ({"parametros": {"genero": "x", "editora": "y"}}, "editora"),  # chave desconhecida
        ({"frequencia_min": 1}, "CHECK"),  # CHECK do banco (5 a 10080)
        ({"frequencia_min": 1440}, "CHECK"),  # diário sem hora
        ({"hora_diario_min": 1440, "frequencia_min": 1440}, "CHECK"),
        ({"titulo": "   "}, "CHECK"),
        ({"referencia_uf": "sp"}, "CHECK"),
        ({"vertical": "outra"}, "outra"),  # vertical não instalada
        ({"fontes": ["nao-existe"]}, "nao-existe"),
        ({"opcoes": {"sumico_apos": 0}}, "sumico_apos"),
        ({"campo_extra": 1}, "campo_extra"),
        ({"parametros": None}, "parametros"),
    ],
)
def test_criar_com_entrada_invalida_e_422(
    cliente: Cliente,
    conn: sqlite3.Connection,
    catalogo_livros: NovoLivros,
    mudanca: dict[str, Any],
    trecho: str,
) -> None:
    r = cliente().post("/monitoramentos", json=_corpo(**mudanca))
    assert r.status_code == 422, r.text
    assert trecho in r.text
    assert _conta(conn, "monitoramento") == 0


@pytest.mark.parametrize(
    ("mudanca", "trecho"),
    [
        ({"parametros": {"genero": 3}}, "genero"),
        ({"frequencia_min": 20000}, "CHECK"),
        ({"titulo": ""}, "CHECK"),
        ({"titulo": None}, "NOT NULL"),
        ({"estado": "apagado"}, "estado"),
        ({"estado": None}, "estado"),
        ({"fontes": None}, "fontes"),
        ({"fontes": ["nao-existe"]}, "nao-existe"),
        ({"opcoes": {"queda_min_cent": 0}}, "queda_min_cent"),
    ],
)
def test_alterar_com_entrada_invalida_e_422(
    cliente: Cliente, catalogo_livros: NovoLivros, mudanca: dict[str, Any], trecho: str
) -> None:
    c = cliente()
    mid = c.post("/monitoramentos", json=_corpo()).json()["id"]
    r = c.patch(f"/monitoramentos/{mid}", json=mudanca)
    assert r.status_code == 422, r.text
    assert trecho in r.text
    assert c.get(f"/monitoramentos/{mid}").json()["titulo"] == "Ficção"


def test_listas_tem_teto_de_200(cliente: Cliente, catalogo_livros: NovoLivros) -> None:
    c = cliente()
    assert c.get("/monitoramentos?limite=200").status_code == 200
    assert c.get("/monitoramentos?limite=201").status_code == 422
    assert c.get("/monitoramentos?limite=0").status_code == 422
    assert c.get("/monitoramentos?deslocamento=-1").status_code == 422


def test_reconciliacao_logo_apos_cada_escrita(
    cliente: Cliente,
    agendador: Agendador,
    catalogo_livros: NovoLivros,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """D111 item 2: criar, alterar e apagar reconciliam os jobs na hora."""
    chamadas: list[int] = []
    original = agendador.reconciliar

    def espia() -> Any:
        chamadas.append(1)
        return original()

    monkeypatch.setattr(agendador, "reconciliar", espia)
    esc = agendador.escalonador
    assert isinstance(esc, EscalonadorFalso)
    c = cliente(agendador)

    mid = c.post("/monitoramentos", json=_corpo()).json()["id"]
    assert len(chamadas) == 1 and job_id(mid) in esc.jobs
    c.patch(f"/monitoramentos/{mid}", json={"estado": "pausado"})
    assert len(chamadas) == 2 and job_id(mid) not in esc.jobs
    c.patch(f"/monitoramentos/{mid}", json={"estado": "ativo", "frequencia_min": 30})
    assert len(chamadas) == 3
    assert esc.jobs[job_id(mid)]["trigger"].interval == timedelta(minutes=30)
    c.delete(f"/monitoramentos/{mid}")
    assert len(chamadas) == 4 and job_id(mid) not in esc.jobs
    # Leituras não reconciliam.
    c.get("/monitoramentos")
    assert len(chamadas) == 4


def test_sem_agendador_escreve_e_nao_reconcilia(
    cliente: Cliente, catalogo_livros: NovoLivros
) -> None:
    c = cliente()
    assert c.post("/monitoramentos", json=_corpo()).status_code == 201


# ---------------------------------------------------------------- execução manual


def test_execucao_manual_202_e_grava_verificacao_manual(
    cliente: Cliente, agendador: Agendador, conn: sqlite3.Connection, catalogo_livros: NovoLivros
) -> None:
    c = cliente(agendador)
    mid = c.post("/monitoramentos", json=_corpo()).json()["id"]
    r = c.post(f"/monitoramentos/{mid}/executar")
    assert r.status_code == 202
    assert r.json() == {"monitoramento_id": mid, "status": "aceita"}
    _drena(c, agendador)
    verificacoes = c.get(f"/monitoramentos/{mid}/verificacoes").json()
    assert [(v["origem"], v["status"], v["itens_validos"]) for v in verificacoes] == [
        ("manual", "ok", 1)
    ]
    assert verificacoes[0]["estatisticas"] is not None
    # Com o FakeFetcher, a requisição foi para o requisicao_log pelo HealthStore do agendador.
    assert _conta(conn, "requisicao_log") == 1
    # Pausado também roda pela execução manual (D108 item 3).
    c.patch(f"/monitoramentos/{mid}", json={"estado": "pausado"})
    assert c.post(f"/monitoramentos/{mid}/executar").status_code == 202
    _drena(c, agendador)
    assert _conta(conn, "verificacao") == 2


def test_execucao_manual_409_404_e_503(
    cliente: Cliente, conn: sqlite3.Connection, catalogo_livros: NovoLivros
) -> None:
    executar = ExecutarFalso()
    ag = Agendador(conn, EscalonadorFalso(), agora=lambda: T0, executar=executar)
    c = cliente(ag)
    mid = c.post("/monitoramentos", json=_corpo()).json()["id"]
    assert c.post("/monitoramentos/999/executar").status_code == 404

    assert c.post(f"/monitoramentos/{mid}/executar").status_code == 202
    r = c.post(f"/monitoramentos/{mid}/executar")  # ainda rodando (D107 item 3)
    assert r.status_code == 409 and "execução" in r.json()["detail"]
    assert c.portal is not None
    c.portal.call(executar.segura.set)
    _drena(c, ag)
    assert len(executar.chamadas) == 1 and executar.chamadas[0]["origem"] == "manual"
    assert not ag.em_execucao(mid)

    c.patch(f"/monitoramentos/{mid}", json={"estado": "arquivado"})
    r = c.post(f"/monitoramentos/{mid}/executar")
    assert r.status_code == 409 and "arquivado" in r.json()["detail"]

    c.patch(f"/monitoramentos/{mid}", json={"estado": "ativo"})
    conn.execute("UPDATE fonte SET ativa = 0")
    r = c.post(f"/monitoramentos/{mid}/executar")
    assert r.status_code == 409 and "fonte ativa" in r.json()["detail"]
    assert len(executar.chamadas) == 1

    sem = cliente()
    assert sem.post(f"/monitoramentos/{mid}/executar").status_code == 503


# ---------------------------------------------------------------- busca avulsa


def test_busca_avulsa_devolve_itens_sem_gravar(
    cliente: Cliente, agendador: Agendador, conn: sqlite3.Connection, catalogo_livros: NovoLivros
) -> None:
    c = cliente(agendador)
    r = c.post("/busca", json={"vertical": "livros", "parametros": {"genero": "ficcao"}})
    assert r.status_code == 200, r.text
    corpo = r.json()
    # loja-b não tem página no FakeFetcher: falha, sem derrubar a resposta.
    assert [(f["fonte"], f["itens"]) for f in corpo["fontes"]] == [("loja-a", 1), ("loja-b", 0)]
    assert corpo["fontes"][0]["outcome"] == "ok"
    assert [i["titulo"] for i in corpo["itens"]] == ["Livro 1"]
    for tabela in ("verificacao", "anuncio", "oferta", "presenca", "evento"):
        assert _conta(conn, tabela) == 0, tabela
    # A saúde e o requisicao_log, sim (D111 item 4).
    assert _conta(conn, "requisicao_log") >= 1

    so_a = c.post(
        "/busca", json={"vertical": "livros", "parametros": {"genero": "x"}, "fontes": ["loja-a"]}
    )
    assert [f["fonte"] for f in so_a.json()["fontes"]] == ["loja-a"]


def test_busca_avulsa_erros(
    cliente: Cliente, agendador: Agendador, conn: sqlite3.Connection, catalogo_livros: NovoLivros
) -> None:
    c = cliente(agendador)
    r = c.post("/busca", json={"vertical": "livros", "parametros": {}})
    assert r.status_code == 422 and "genero" in r.text
    r = c.post(
        "/busca", json={"vertical": "livros", "parametros": {"genero": "x"}, "fontes": ["z"]}
    )
    assert r.status_code == 422 and "z" in r.json()["detail"]
    r = c.post("/busca", json={"vertical": "outra", "parametros": {}})
    assert r.status_code == 422
    conn.execute("UPDATE fonte SET ativa = 0")
    r = c.post("/busca", json={"vertical": "livros", "parametros": {"genero": "x"}})
    assert r.status_code == 409
    assert _conta(conn, "requisicao_log") == 0


def test_busca_avulsa_503_sem_agendador(
    cliente: Cliente, conn: sqlite3.Connection, catalogo_livros: NovoLivros
) -> None:
    r = cliente().post("/busca", json={"vertical": "livros", "parametros": {"genero": "x"}})
    assert r.status_code == 503
    for tabela in ("verificacao", "oferta", "requisicao_log"):
        assert _conta(conn, tabela) == 0


# ---------------------------------------------------------------- ofertas, verificações, eventos


def test_ofertas_verificacoes_e_eventos_paginados(
    cliente: Cliente,
    conn: sqlite3.Connection,
    mon: int,
    rodar: Callable[..., ResumoVerificacao],
    item: Callable[..., dict[str, Any]],
) -> None:
    rodar([item("1"), item("2")], minutos=0)
    rodar([item("2"), item("3")], minutos=10)
    c = cliente()
    todas = c.get(f"/monitoramentos/{mon}/ofertas").json()
    # Ordem de ultima_vez decrescente (D112 item 6).
    assert [o["codigo_na_fonte"] for o in todas] == ["2", "3", "1"]
    assert todas[0]["preco_aluguel_cent"] == 300000 and todas[0]["total_completo"] is True
    assert [
        o["codigo_na_fonte"]
        for o in c.get(f"/monitoramentos/{mon}/ofertas?limite=1&deslocamento=1").json()
    ] == ["3"]
    verificacoes = c.get(f"/monitoramentos/{mon}/verificacoes").json()
    assert len(verificacoes) == 2 and verificacoes[0]["id"] > verificacoes[1]["id"]
    assert verificacoes[1]["baseline"] is True
    assert len(c.get(f"/monitoramentos/{mon}/verificacoes?limite=1&deslocamento=1").json()) == 1
    assert c.get("/monitoramentos/999/ofertas").status_code == 404
    assert c.get("/monitoramentos/999/verificacoes").status_code == 404

    nao_vistos = conn.execute(
        "SELECT COUNT(*) FROM evento WHERE monitoramento_id = ? AND vista_em IS NULL", (mon,)
    ).fetchone()[0]
    assert nao_vistos >= 1
    r = c.post(f"/monitoramentos/{mon}/eventos/vistos")
    assert r.status_code == 200 and r.json() == {"marcados": nao_vistos}
    assert c.post(f"/monitoramentos/{mon}/eventos/vistos").json() == {"marcados": 0}
    assert c.post("/monitoramentos/999/eventos/vistos").status_code == 404


def test_lista_de_ofertas_esconde_excluidos(
    cliente: Cliente,
    conn: sqlite3.Connection,
    mon: int,
    rodar: Callable[..., ResumoVerificacao],
    item: Callable[..., dict[str, Any]],
) -> None:
    from scraper_platform.store import marcar_exclusao

    rodar([item("1"), item("2")], minutos=0)
    anuncio = conn.execute("SELECT id FROM anuncio WHERE codigo_na_fonte = '1'").fetchone()[0]
    marcar_exclusao(conn, mon, anuncio, True, motivo="descartado", agora=T0)
    c = cliente()
    assert [o["codigo_na_fonte"] for o in c.get(f"/monitoramentos/{mon}/ofertas").json()] == ["2"]
    com = c.get(f"/monitoramentos/{mon}/ofertas?incluir_excluidos=true").json()
    assert {o["codigo_na_fonte"]: o["excluido"] for o in com} == {"1": True, "2": False}


# ---------------------------------------------------------------- modo do processo (servir)


def test_lifespan_abre_banco_e_hospeda_agendador(
    caminho_banco: Path, conn: sqlite3.Connection
) -> None:
    """Sem ``recursos``: o ``lifespan`` abre o banco e, se ligado, o agendador (D111 item 1)."""
    with TestClient(create_app(_config(caminho_banco, scheduler_enabled=False))) as c:
        assert c.get("/health").json() == {"status": "ok", "agendador": False}
        assert c.get("/monitoramentos", headers=AUTH).json() == []
        assert (
            c.post("/busca", headers=AUTH, json={"vertical": "x", "parametros": {}}).status_code
            == 503
        )
    with TestClient(create_app(_config(caminho_banco, scheduler_enabled=True))) as c:
        assert c.get("/health").json() == {"status": "ok", "agendador": True}


def test_lifespan_recusa_banco_nao_migrado(tmp_path: Path) -> None:
    vazio = tmp_path / "vazio.db"
    abrir(vazio).close()
    with pytest.raises(Exception, match="migrar"):  # noqa: B017, PT011
        with TestClient(create_app(_config(vazio))):
            pass


def test_nada_e_criado_na_importacao() -> None:
    """Issue 26: nenhuma aplicação, conexão ou agendador em variável de módulo."""
    import scraper_platform.api.app as app_mod
    import scraper_platform.api.recursos as recursos_mod
    import scraper_platform.api.rotas as rotas_mod

    for modulo in (app_mod, recursos_mod, rotas_mod):
        for nome, valor in vars(modulo).items():
            assert not isinstance(valor, FastAPI | sqlite3.Connection | Agendador), nome


# ---------------------------------------------------------------- comando


@pytest.fixture
def uvicorn_falso(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    chamadas: list[dict[str, Any]] = []

    def run(app: Any, **kw: Any) -> None:
        chamadas.append({"app": app, **kw})

    monkeypatch.setattr(cli.uvicorn, "run", run)
    return chamadas


def _ambiente(monkeypatch: pytest.MonkeyPatch, valores: Mapping[str, str]) -> None:
    for nome in ("IMOVEIS_API_TOKEN", "IMOVEIS_HOST", "IMOVEIS_PORT", "IMOVEIS_CORS_ORIGINS"):
        monkeypatch.delenv(nome, raising=False)
    for nome, valor in valores.items():
        monkeypatch.setenv(nome, valor)


def test_servir_sobe_uvicorn_com_um_worker(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    uvicorn_falso: list[dict[str, Any]],
) -> None:
    db = tmp_path / "s.db"
    c = abrir(db)
    migrar(c, agora=T0)
    c.close()
    _ambiente(
        monkeypatch,
        {"IMOVEIS_API_TOKEN": TOKEN, "IMOVEIS_HOST": "0.0.0.0", "IMOVEIS_PORT": "8123"},  # noqa: S104
    )
    assert cli.main(["--db", str(db), "servir"]) == 0
    assert len(uvicorn_falso) == 1
    chamada = uvicorn_falso[0]
    assert (chamada["host"], chamada["port"], chamada["workers"]) == ("0.0.0.0", 8123, 1)  # noqa: S104


@pytest.mark.parametrize("token", [None, "", "x" * 31])
def test_servir_recusa_token_ausente_ou_curto(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    uvicorn_falso: list[dict[str, Any]],
    token: str | None,
) -> None:
    db = tmp_path / "s.db"
    cli.main(["--db", str(db), "migrar"])
    _ambiente(monkeypatch, {} if token is None else {"IMOVEIS_API_TOKEN": token})
    assert cli.main(["--db", str(db), "servir"]) == 1
    assert "IMOVEIS_API_TOKEN" in capsys.readouterr().err
    assert uvicorn_falso == []


def test_servir_recusa_banco_ausente_ou_nao_migrado(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    uvicorn_falso: list[dict[str, Any]],
) -> None:
    _ambiente(monkeypatch, {"IMOVEIS_API_TOKEN": TOKEN})
    assert cli.main(["--db", str(tmp_path / "nao.db"), "servir"]) == 1
    assert "migrar" in capsys.readouterr().err
    vazio = tmp_path / "vazio.db"
    abrir(vazio).close()
    assert cli.main(["--db", str(vazio), "servir"]) == 1
    assert "BancoNaoMigradoError" in capsys.readouterr().err
    assert uvicorn_falso == []


def test_gerar_token(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["gerar-token"]) == 0
    primeiro = capsys.readouterr().out.strip()
    cli.main(["gerar-token"])
    segundo = capsys.readouterr().out.strip()
    assert len(primeiro) >= 32 and primeiro != segundo


def test_config_da_api() -> None:
    c = Config.do_ambiente(
        {
            "IMOVEIS_API_TOKEN": f" {TOKEN} ",
            "IMOVEIS_CORS_ORIGINS": "http://a.test, ,http://b.test",
            "IMOVEIS_HOST": "0.0.0.0",  # noqa: S104
            "IMOVEIS_PORT": "9000",
        }
    )
    assert (c.api_token, c.cors_origins, c.host, c.port) == (
        TOKEN,
        ("http://a.test", "http://b.test"),
        "0.0.0.0",  # noqa: S104
        9000,
    )
    assert TOKEN not in repr(c)
    padrao = Config.do_ambiente({})
    assert (padrao.api_token, padrao.cors_origins, padrao.host, padrao.port) == (
        "",
        (),
        "127.0.0.1",
        8000,
    )
    for porta in ("http", "0", "70000"):
        with pytest.raises(ConfigError, match="IMOVEIS_PORT"):
            Config.do_ambiente({"IMOVEIS_PORT": porta})
