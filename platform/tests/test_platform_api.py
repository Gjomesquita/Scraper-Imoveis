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
from scraper_platform.api.app import hosts_desta_maquina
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
    assert cliente(token=False).get("/health").json() == {
        "status": "ok",
        "agendador": False,
        "autenticacao": "token",
    }
    r = cliente(agendador, token=False).get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "agendador": True, "autenticacao": "token"}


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
        concreto = (
            caminho.replace("{monitoramento_id}", "1")
            .replace("{anuncio_id}", "1")
            .replace("{slug}", "livros")
        )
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


def test_sem_docs_e_openapi_so_com_token(cliente: Cliente) -> None:
    """D113 item 1: sem ``/docs`` e ``/redoc``; ``/openapi.json`` continua atrás do token."""
    c = cliente()
    for caminho in ("/docs", "/redoc", "/docs/oauth2-redirect"):
        assert c.get(caminho).status_code == 404, caminho
    assert cliente(token=False).get("/openapi.json").status_code == 401
    r = c.get("/openapi.json")
    assert r.status_code == 200
    spec = r.json()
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
        "/monitoramentos/{monitoramento_id}/eventos",
        "/monitoramentos/{monitoramento_id}/sumidos",
        "/monitoramentos/{monitoramento_id}/ofertas/{anuncio_id}/favorito",
        "/monitoramentos/{monitoramento_id}/ofertas/{anuncio_id}/exclusao",
        "/monitoramentos/{monitoramento_id}/ofertas/{anuncio_id}/historico",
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


@pytest.mark.parametrize("metodo", ["GET", "POST", "PUT", "PATCH", "DELETE"])
def test_cors_libera_todos_os_metodos_da_api(cliente: Cliente, metodo: str) -> None:
    """D114 item 1: favorito e exclusão usam PUT; o preflight de cada método passa."""
    r = cliente().options(
        "/monitoramentos/1/ofertas/1/favorito",
        headers={
            "Origin": ORIGEM,
            "Access-Control-Request-Method": metodo,
            "Access-Control-Request-Headers": "authorization,content-type",
        },
    )
    assert r.status_code == 200
    assert metodo in r.headers["access-control-allow-methods"]


def test_create_app_recusa_token_curto(caminho_banco: Path) -> None:
    with pytest.raises(ConfigError, match="mínimo"):
        create_app(Config(db_path=caminho_banco, api_token="curto"))  # noqa: S106
    with pytest.raises(ConfigError, match="gerar-token"):
        create_app(Config(db_path=caminho_banco))


# ---------------------------------------------------------------- modo desligada (D122)

LOCAL = "http://127.0.0.1:8000"


@pytest.fixture
def cliente_local(
    conn: sqlite3.Connection, caminho_banco: Path, livros_m: VerticalRegistrada
) -> Iterator[Cliente]:
    """``TestClient`` no modo ``desligada``, sem token, com ``Host`` 127.0.0.1:8000."""
    abertos: list[TestClient] = []

    def fabrica(agendador: Agendador | None = None, *, base_url: str = LOCAL) -> TestClient:
        recursos = Recursos(
            conn, agendador, resolver_vertical=_resolver(livros_m), agora=lambda: T0
        )
        config = Config(db_path=caminho_banco, cors_origins=(ORIGEM,), autenticacao="desligada")
        c = TestClient(create_app(config, recursos=recursos), base_url=base_url)
        c.__enter__()
        abertos.append(c)
        return c

    yield fabrica
    for c in abertos:
        c.__exit__(None, None, None)


def test_desligada_dispensa_o_token_e_o_health_diz_o_modo(
    cliente_local: Cliente, catalogo_livros: NovoLivros
) -> None:
    c = cliente_local()
    assert c.get("/health").json() == {
        "status": "ok",
        "agendador": False,
        "autenticacao": "desligada",
    }
    assert c.get("/verticais").status_code == 200
    assert c.get("/monitoramentos").json() == []
    assert c.get("/openapi.json").status_code == 200
    criado = c.post("/monitoramentos", json=_corpo())
    assert criado.status_code == 201, criado.text
    # Um Authorization qualquer não atrapalha: o modo ignora o token.
    assert c.get("/verticais", headers={"Authorization": "Bearer errado"}).status_code == 200


@pytest.mark.parametrize(
    "host", ["127.0.0.1:8000", "localhost:8000", "[::1]:8000", "LOCALHOST:8000"]
)
def test_desligada_aceita_host_desta_maquina(cliente_local: Cliente, host: str) -> None:
    c = cliente_local()
    assert c.get("/monitoramentos", headers={"Host": host}).status_code == 200


@pytest.mark.parametrize(
    "host",
    [
        "atacante.test:8000",  # troca de DNS: o nome do site do atacante chega no Host
        "atacante.test",
        "127.0.0.1:9999",  # outra porta
        "localhost",  # sem porta, com a API fora da 80
        "192.168.0.10:8000",
        "127.0.0.1.atacante.test:8000",
    ],
)
def test_desligada_recusa_host_de_fora(cliente_local: Cliente, host: str) -> None:
    c = cliente_local()
    for caminho in ("/monitoramentos", "/health", "/openapi.json"):
        r = c.get(caminho, headers={"Host": host})
        assert r.status_code == 403, (caminho, host, r.status_code)
        assert "Host" in r.json()["detail"]


def test_desligada_so_aceita_origens_do_cors(cliente_local: Cliente) -> None:
    c = cliente_local()
    ok = c.get("/monitoramentos", headers={"Origin": ORIGEM})
    assert ok.status_code == 200
    assert ok.headers["access-control-allow-origin"] == ORIGEM
    for origem in (
        "http://intruso.test",
        "null",
        f"{ORIGEM}.intruso.test",
        "http://127.0.0.1:9999",
    ):
        for metodo, caminho in (
            ("GET", "/monitoramentos"),
            ("POST", "/monitoramentos/1/executar"),
            ("GET", "/health"),
        ):
            r = c.request(metodo, caminho, headers={"Origin": origem})
            assert r.status_code == 403, (origem, metodo, caminho, r.status_code)
            assert "origem" in r.json()["detail"]
    # Sem Origin (curl, scripts): passa.
    assert c.get("/monitoramentos").status_code == 200


def test_desligada_preflight_segue_com_o_cors(cliente_local: Cliente) -> None:
    c = cliente_local()
    preflight = {
        "Access-Control-Request-Method": "PUT",
        "Access-Control-Request-Headers": "content-type",
    }
    ok = c.options("/monitoramentos/1/ofertas/1/favorito", headers={"Origin": ORIGEM, **preflight})
    assert ok.status_code == 200
    assert ok.headers["access-control-allow-origin"] == ORIGEM
    fora = c.options("/monitoramentos", headers={"Origin": "http://intruso.test", **preflight})
    assert fora.status_code == 400


def test_hosts_desta_maquina_omitem_a_porta_so_na_80() -> None:
    assert hosts_desta_maquina(8000) == {"127.0.0.1:8000", "localhost:8000", "[::1]:8000"}
    assert {"127.0.0.1", "localhost", "[::1]"} <= hosts_desta_maquina(80)


@pytest.mark.parametrize("host", ["127.0.0.1", "::1", "localhost", " LocalHost "])
def test_create_app_desligada_aceita_host_local_sem_token(caminho_banco: Path, host: str) -> None:
    create_app(Config(db_path=caminho_banco, host=host, autenticacao="desligada"))


@pytest.mark.parametrize("host", ["0.0.0.0", "192.168.0.10", "::", "minha-maquina"])  # noqa: S104
def test_create_app_desligada_recusa_host_de_fora(caminho_banco: Path, host: str) -> None:
    with pytest.raises(ConfigError, match="IMOVEIS_AUTH=token"):
        create_app(
            Config(db_path=caminho_banco, api_token=TOKEN, host=host, autenticacao="desligada")
        )


@pytest.mark.parametrize("host", ["0.0.0.0", "::"])  # noqa: S104
def test_create_app_desligada_com_publicacao_local_aceita_host_de_fora(
    caminho_banco: Path, host: str
) -> None:
    """D126 item 1: a imagem Docker publica a porta só em 127.0.0.1."""
    create_app(
        Config(db_path=caminho_banco, host=host, autenticacao="desligada", publicacao_local=True)
    )


def test_publicacao_local_lida_do_ambiente() -> None:
    assert Config.do_ambiente({}).publicacao_local is False
    assert Config.do_ambiente({"IMOVEIS_PUBLICACAO_LOCAL": "true"}).publicacao_local is True
    with pytest.raises(ConfigError, match="IMOVEIS_PUBLICACAO_LOCAL"):
        Config.do_ambiente({"IMOVEIS_PUBLICACAO_LOCAL": "talvez"})


def test_desligada_aceita_a_origem_do_proprio_app(cliente_local: Cliente) -> None:
    """D126 item 4: o front servido pela API manda Origin igual ao endereço dela."""
    c = cliente_local()
    for origem in ("http://127.0.0.1:8000", "http://localhost:8000", "http://[::1]:8000"):
        r = c.post("/monitoramentos/999/executar", headers={"Origin": origem})
        assert r.status_code != 403, (origem, r.status_code)
    assert c.get("/monitoramentos", headers={"Origin": "http://localhost:8001"}).status_code == 403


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
        ({"referencia_cidade": "Santos"}, "referencia_cidade"),  # D119 item 1
        ({"referencia_uf": "SP"}, "referencia_uf"),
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


def test_alterar_e_atomico(
    cliente: Cliente, conn: sqlite3.Connection, catalogo_livros: NovoLivros
) -> None:
    """D113 item 2: o CHECK que falha depois da troca de fontes desfaz também as fontes."""
    c = cliente()
    mon = c.post("/monitoramentos", json=_corpo()).json()
    r = c.patch(
        f"/monitoramentos/{mon['id']}",
        json={"fontes": ["loja-a", "loja-b"], "frequencia_min": 1, "titulo": "Outro"},
    )
    assert r.status_code == 422 and "CHECK" in r.text
    depois = c.get(f"/monitoramentos/{mon['id']}").json()
    assert depois == mon  # fontes, título e atualizado_em intactos
    assert not conn.in_transaction


def test_sem_cidade_de_referencia(cliente: Cliente, catalogo_livros: NovoLivros) -> None:
    """D119 item 1: a referência sai da API; enviar é chave desconhecida (422) e a saída não a traz.

    As colunas ``referencia_cidade`` e ``referencia_uf`` continuam no banco, sem uso.
    """
    c = cliente()
    mon = c.post("/monitoramentos", json=_corpo()).json()
    assert not {"referencia_cidade", "referencia_uf"} & set(mon)
    for campo, valor in (("referencia_cidade", "Santos"), ("referencia_uf", "SP")):
        r = c.patch(f"/monitoramentos/{mon['id']}", json={campo: valor})
        assert r.status_code == 422 and campo in r.text, r.text
    assert c.get(f"/monitoramentos/{mon['id']}").json() == mon
    assert not {"referencia_cidade", "referencia_uf"} & set(c.get("/monitoramentos").json()[0])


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


def test_lista_de_ofertas_traz_uf_tipo_e_atributos(
    cliente: Cliente,
    mon: int,
    rodar: Callable[..., ResumoVerificacao],
    item: Callable[..., dict[str, Any]],
) -> None:
    """D114 item 2: UF, tipo (slug, D52), área, quartos, banheiros e vagas da oferta corrente."""
    sem_atributos = {k: None for k in ("tipo_imovel", "area_m2", "quartos", "banheiros", "vagas")}
    rodar([item("1"), item("2", uf=None, atributos=sem_atributos)], minutos=0)
    lista = {
        o["codigo_na_fonte"]: o for o in cliente().get(f"/monitoramentos/{mon}/ofertas").json()
    }
    campos = ("uf", "cidade", "tipo_imovel", "area_m2", "quartos", "banheiros", "vagas")
    assert {k: lista["1"][k] for k in campos} == {
        "uf": "SP",
        "cidade": "Santos",
        "tipo_imovel": "apartamento",
        "area_m2": 80.0,
        "quartos": 2,
        "banheiros": 1,
        "vagas": 1,
    }
    assert {k: lista["2"][k] for k in campos} == {
        "uf": None,
        "cidade": "Santos",
        "tipo_imovel": None,
        "area_m2": None,
        "quartos": None,
        "banheiros": None,
        "vagas": None,
    }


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


def _anuncio(conn: sqlite3.Connection, codigo: str) -> int:
    return int(
        conn.execute("SELECT id FROM anuncio WHERE codigo_na_fonte = ?", (codigo,)).fetchone()[0]
    )


def _marca(conn: sqlite3.Connection, mon: int, anuncio: int) -> dict[str, Any] | None:
    linha = conn.execute(
        "SELECT favorito, favorito_em, excluido, excluido_em, motivo_exclusao FROM marca_anuncio"
        " WHERE monitoramento_id = ? AND anuncio_id = ?",
        (mon, anuncio),
    ).fetchone()
    return dict(linha) if linha is not None else None


def test_favorito_por_monitoramento(
    cliente: Cliente,
    conn: sqlite3.Connection,
    mon: int,
    mon2: int,
    rodar: Callable[..., ResumoVerificacao],
    item: Callable[..., dict[str, Any]],
) -> None:
    rodar([item("1")], minutos=0)
    a = _anuncio(conn, "1")
    c = cliente()
    url = f"/monitoramentos/{mon}/ofertas/{a}/favorito"
    r = c.put(url, json={"favorito": True})
    assert r.status_code == 204
    assert _marca(conn, mon, a) == {
        "favorito": 1,
        "favorito_em": "2026-12-07T12:00:00Z",
        "excluido": 0,
        "excluido_em": None,
        "motivo_exclusao": None,
    }
    assert c.get(f"/monitoramentos/{mon}/ofertas").json()[0]["favorito"] is True
    assert c.put(url, json={"favorito": False}).status_code == 204
    assert _marca(conn, mon, a) is None  # a linha só existe com marcação
    # 404: monitoramento inexistente, oferta inexistente, oferta de outro monitoramento.
    assert (
        c.put(f"/monitoramentos/999/ofertas/{a}/favorito", json={"favorito": True}).status_code
        == 404
    )
    assert (
        c.put(f"/monitoramentos/{mon}/ofertas/999/favorito", json={"favorito": True}).status_code
        == 404
    )
    assert (
        c.put(f"/monitoramentos/{mon2}/ofertas/{a}/favorito", json={"favorito": True}).status_code
        == 404
    )
    assert c.put(url, json={}).status_code == 422
    assert cliente(token=False).put(url, json={"favorito": True}).status_code == 401
    assert _marca(conn, mon, a) is None and _marca(conn, mon2, a) is None


def test_exclusao_com_motivo(
    cliente: Cliente,
    conn: sqlite3.Connection,
    mon: int,
    rodar: Callable[..., ResumoVerificacao],
    item: Callable[..., dict[str, Any]],
) -> None:
    rodar([item("1"), item("2")], minutos=0)
    a = _anuncio(conn, "1")
    c = cliente()
    url = f"/monitoramentos/{mon}/ofertas/{a}/exclusao"
    for corpo in (
        {"excluido": True},
        {"excluido": True, "motivo": None},
        {"excluido": True, "motivo": "outro"},
        {"motivo": "descartado"},
    ):
        r = c.put(url, json=corpo)
        assert r.status_code == 422, corpo
    assert _marca(conn, mon, a) is None
    assert c.put(url, json={"excluido": True, "motivo": "descartado"}).status_code == 204
    marca = _marca(conn, mon, a)
    assert marca is not None
    assert (marca["excluido"], marca["motivo_exclusao"]) == (1, "descartado")
    assert [o["codigo_na_fonte"] for o in c.get(f"/monitoramentos/{mon}/ofertas").json()] == ["2"]
    assert c.put(url, json={"excluido": False}).status_code == 204
    assert _marca(conn, mon, a) is None
    assert (
        c.put(f"/monitoramentos/999/ofertas/{a}/exclusao", json={"excluido": False}).status_code
        == 404
    )
    assert (
        c.put(f"/monitoramentos/{mon}/ofertas/999/exclusao", json={"excluido": False}).status_code
        == 404
    )
    assert (
        cliente(token=False).put(url, json={"excluido": True, "motivo": "encerrado"}).status_code
        == 401
    )
    assert _marca(conn, mon, a) is None


def test_sumidos(
    cliente: Cliente,
    conn: sqlite3.Connection,
    mon: int,
    rodar: Callable[..., ResumoVerificacao],
    item: Callable[..., dict[str, Any]],
) -> None:
    rodar([item("A"), item("B"), item("C")], minutos=0)
    rodar([item("A"), item("C")], minutos=30)
    for minutos in (60, 120, 180):
        rodar([item("A")], minutos=minutos)
    c = cliente()
    # Padrão: opcoes.sumico_apos = 3 (D98).
    r = c.get(f"/monitoramentos/{mon}/sumidos")
    assert r.status_code == 200
    assert [(s["codigo_na_fonte"], s["ausencias"]) for s in r.json()] == [("C", 3), ("B", 4)]
    assert r.json()[0] == {
        "anuncio_id": _anuncio(conn, "C"),
        "fonte_slug": "olx-imoveis",
        "codigo_na_fonte": "C",
        "titulo": "Apartamento C",
        "link": "https://sp.fixture.invalid/imoveis/C",
        "ultima_vez": "2026-12-07T12:30:00Z",
        "ausencias": 3,
    }
    assert [s["codigo_na_fonte"] for s in c.get(f"/monitoramentos/{mon}/sumidos?n=4").json()] == [
        "B"
    ]
    pagina = c.get(f"/monitoramentos/{mon}/sumidos?limite=1&deslocamento=1").json()
    assert [s["codigo_na_fonte"] for s in pagina] == ["B"]
    assert c.get(f"/monitoramentos/{mon}/sumidos?n=0").status_code == 422
    assert c.get(f"/monitoramentos/{mon}/sumidos?limite=201").status_code == 422
    assert c.get("/monitoramentos/999/sumidos").status_code == 404
    assert cliente(token=False).get(f"/monitoramentos/{mon}/sumidos").status_code == 401


def test_eventos(
    cliente: Cliente,
    conn: sqlite3.Connection,
    mon: int,
    rodar: Callable[..., ResumoVerificacao],
    item: Callable[..., dict[str, Any]],
) -> None:
    rodar([item("1")], minutos=0)  # baseline: sem eventos
    rodar([item("1"), item("2")], minutos=10)
    rodar([item("1", preco_aluguel_cent=250000), item("2"), item("3")], minutos=20)
    c = cliente()
    r = c.get(f"/monitoramentos/{mon}/eventos")
    assert r.status_code == 200
    eventos = r.json()
    assert eventos == sorted(eventos, key=lambda e: (e["criado_em"], e["id"]), reverse=True)
    tipos = {(e["tipo"], e["codigo_na_fonte"]) for e in eventos}
    assert {("novo", "2"), ("novo", "3"), ("queda_preco", "1")} <= tipos
    queda = next(e for e in eventos if e["tipo"] == "queda_preco")
    assert queda["dados"]["para_cent"] == 250000 and queda["vista_em"] is None
    assert "dados_json" not in queda
    total = len(eventos)
    assert len(c.get(f"/monitoramentos/{mon}/eventos?limite=1").json()) == 1
    assert c.get(f"/monitoramentos/{mon}/eventos?limite=2&deslocamento=1").json() == eventos[1:3]
    assert len(c.get(f"/monitoramentos/{mon}/eventos?so_nao_vistos=true").json()) == total
    c.post(f"/monitoramentos/{mon}/eventos/vistos")
    assert c.get(f"/monitoramentos/{mon}/eventos?so_nao_vistos=true").json() == []
    assert all(e["vista_em"] for e in c.get(f"/monitoramentos/{mon}/eventos").json())
    assert c.get("/monitoramentos/999/eventos").status_code == 404
    assert c.get(f"/monitoramentos/{mon}/eventos?deslocamento=-1").status_code == 422
    assert cliente(token=False).get(f"/monitoramentos/{mon}/eventos").status_code == 401


def test_historico_de_preco(
    cliente: Cliente,
    conn: sqlite3.Connection,
    mon: int,
    mon2: int,
    rodar: Callable[..., ResumoVerificacao],
    item: Callable[..., dict[str, Any]],
) -> None:
    rodar([item("1")], minutos=0)
    rodar([item("1", preco_aluguel_cent=280000)], minutos=10)
    rodar([item("1", preco_aluguel_cent=280000, atributos={"iptu_cent": 12000})], minutos=20)
    a = _anuncio(conn, "1")
    c = cliente()
    url = f"/monitoramentos/{mon}/ofertas/{a}/historico"
    r = c.get(url)
    assert r.status_code == 200
    historico = r.json()
    assert [(h["mudanca"], h["preco_aluguel_cent"], h["iptu_cent"]) for h in historico] == [
        ("inicial", 300000, 10000),
        ("preco", 280000, 10000),
        ("custos", 280000, 12000),
    ]
    assert historico[-1]["substituida_em"] is None
    assert historico[0]["substituida_em"] == "2026-12-07T12:10:00Z"
    assert c.get(f"{url}?limite=1&deslocamento=2").json() == historico[2:]
    assert c.get(f"/monitoramentos/999/ofertas/{a}/historico").status_code == 404
    assert c.get(f"/monitoramentos/{mon}/ofertas/999/historico").status_code == 404
    assert c.get(f"/monitoramentos/{mon2}/ofertas/{a}/historico").status_code == 404
    assert cliente(token=False).get(url).status_code == 401


# ---------------------------------------------------------------- modo do processo (servir)


def test_lifespan_abre_banco_e_hospeda_agendador(
    caminho_banco: Path, conn: sqlite3.Connection
) -> None:
    """Sem ``recursos``: o ``lifespan`` abre o banco e, se ligado, o agendador (D111 item 1)."""
    with TestClient(create_app(_config(caminho_banco, scheduler_enabled=False))) as c:
        assert c.get("/health").json()["agendador"] is False
        assert c.get("/monitoramentos", headers=AUTH).json() == []
        assert (
            c.post("/busca", headers=AUTH, json={"vertical": "x", "parametros": {}}).status_code
            == 503
        )
    with TestClient(create_app(_config(caminho_banco, scheduler_enabled=True))) as c:
        assert c.get("/health").json()["agendador"] is True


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
    for nome in (
        "IMOVEIS_API_TOKEN",
        "IMOVEIS_HOST",
        "IMOVEIS_PORT",
        "IMOVEIS_CORS_ORIGINS",
        "IMOVEIS_AUTH",
    ):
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


def test_servir_desligada_sobe_sem_token_e_avisa_no_log(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    uvicorn_falso: list[dict[str, Any]],
) -> None:
    db = tmp_path / "s.db"
    cli.main(["--db", str(db), "migrar"])
    _ambiente(monkeypatch, {"IMOVEIS_AUTH": "desligada"})
    with caplog.at_level("WARNING", logger="scraper_platform.api"):
        assert cli.main(["--db", str(db), "servir"]) == 0
    assert len(uvicorn_falso) == 1
    assert uvicorn_falso[0]["host"] == "127.0.0.1"
    assert "sem token" in caplog.text


def test_servir_desligada_recusa_host_de_fora(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    uvicorn_falso: list[dict[str, Any]],
) -> None:
    db = tmp_path / "s.db"
    cli.main(["--db", str(db), "migrar"])
    capsys.readouterr()
    _ambiente(
        monkeypatch,
        {"IMOVEIS_AUTH": "desligada", "IMOVEIS_HOST": "0.0.0.0", "IMOVEIS_API_TOKEN": TOKEN},  # noqa: S104
    )
    assert cli.main(["--db", str(db), "servir"]) == 1
    erro = capsys.readouterr().err
    assert "IMOVEIS_AUTH=desligada" in erro and "0.0.0.0" in erro  # noqa: S104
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


def test_config_imoveis_auth() -> None:
    """D122 item 1: ``token`` é o padrão; ``desligada`` é a outra opção."""
    assert Config.do_ambiente({}).autenticacao == "token"
    assert Config.do_ambiente({"IMOVEIS_AUTH": " "}).autenticacao == "token"
    assert Config.do_ambiente({"IMOVEIS_AUTH": "token"}).autenticacao == "token"
    assert Config.do_ambiente({"IMOVEIS_AUTH": " Desligada "}).autenticacao == "desligada"
    for valor in ("off", "false", "nenhuma"):
        with pytest.raises(ConfigError, match="IMOVEIS_AUTH"):
            Config.do_ambiente({"IMOVEIS_AUTH": valor})
