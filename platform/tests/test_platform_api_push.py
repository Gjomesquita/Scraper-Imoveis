"""Rotas de push da API (contrato da D124): chave, inscrição, desinscrição e teste.

Herméticas: o ``Notificador`` usa um canal falso (nenhum serviço de push é chamado) e a
``create_app`` recebe a conexão do banco temporário. No modo ``servir`` (sem ``recursos``), o
``lifespan`` monta o notificador da configuração.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from scraper_platform.api import Recursos, create_app
from scraper_platform.config import Config
from scraper_platform.notificacoes import (
    Inscricao,
    Notificacao,
    Notificador,
    ResultadoEnvio,
    gerar_par_vapid,
)
from scraper_platform.store import listar_assinaturas

T0 = datetime(2026, 12, 7, 12, 0, 0, tzinfo=UTC)
TOKEN = "k" * 40
AUTH = {"Authorization": f"Bearer {TOKEN}"}
ENDPOINT = "https://push.servico.test/abc"
CORPO = {
    "endpoint": ENDPOINT,
    "keys": {"p256dh": "chave-p256dh", "auth": "segredo"},
    "user_agent": "Firefox no Linux",
}


class CanalFalso:
    def __init__(self, respostas: dict[str, ResultadoEnvio] | None = None) -> None:
        self.respostas = respostas or {}
        self.envios: list[tuple[Inscricao, Notificacao]] = []

    def enviar(self, inscricao: Inscricao, notificacao: Notificacao) -> ResultadoEnvio:
        self.envios.append((inscricao, notificacao))
        return self.respostas.get(inscricao.endpoint, ResultadoEnvio(ok=True, status_http=201))


Cliente = Callable[..., TestClient]


@pytest.fixture
def cliente(conn: sqlite3.Connection, caminho_banco: Path) -> Iterator[Cliente]:
    abertos: list[TestClient] = []

    def fabrica(canal: CanalFalso | None = None, *, token: bool = True) -> TestClient:
        notificador = Notificador(conn, canal, chave_publica="chave-publica", agora=lambda: T0)
        recursos = Recursos(conn, agora=lambda: T0, notificador=notificador)
        config = Config(db_path=caminho_banco, api_token=TOKEN)
        c = TestClient(create_app(config, recursos=recursos))
        c.__enter__()
        abertos.append(c)
        if token:
            c.headers.update(AUTH)
        return c

    yield fabrica
    for c in abertos:
        c.__exit__(None, None, None)


def _linhas(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    return [dict(r) for r in conn.execute("SELECT * FROM push_assinatura ORDER BY id")]


@pytest.mark.parametrize(
    ("metodo", "caminho", "corpo"),
    [
        ("GET", "/push/chave", None),
        ("POST", "/push/assinaturas", CORPO),
        ("DELETE", "/push/assinaturas", {"endpoint": ENDPOINT}),
        ("POST", "/push/teste", None),
    ],
)
def test_rotas_de_push_exigem_token(
    cliente: Cliente, conn: sqlite3.Connection, metodo: str, caminho: str, corpo: Any
) -> None:
    c = cliente(CanalFalso(), token=False)
    assert c.request(metodo, caminho, json=corpo).status_code == 401
    assert _linhas(conn) == []


def test_chave_publica(cliente: Cliente) -> None:
    r = cliente(CanalFalso()).get("/push/chave")
    assert (r.status_code, r.json()) == (200, {"chave_publica": "chave-publica"})


def test_sem_chave_vapid_chave_e_teste_respondem_503(cliente: Cliente) -> None:
    c = cliente(None)  # notificador sem canal: push desligado
    assert c.get("/push/chave").status_code == 503
    assert c.post("/push/teste").status_code == 503
    # Inscrever e desinscrever funcionam assim mesmo.
    assert c.post("/push/assinaturas", json=CORPO).status_code == 201
    assert c.request("DELETE", "/push/assinaturas", json={"endpoint": ENDPOINT}).status_code == 204


def test_sem_notificador_chave_responde_503(conn: sqlite3.Connection, caminho_banco: Path) -> None:
    app = create_app(Config(db_path=caminho_banco, api_token=TOKEN), recursos=Recursos(conn))
    with TestClient(app) as c:
        assert c.get("/push/chave", headers=AUTH).status_code == 503


def test_inscrever_atualiza_e_reativa_pelo_endpoint(
    cliente: Cliente, conn: sqlite3.Connection
) -> None:
    c = cliente(CanalFalso())
    r = c.post("/push/assinaturas", json={**CORPO, "expirationTime": None})
    assert (r.status_code, r.content) == (201, b"")
    (linha,) = _linhas(conn)
    assert (linha["endpoint"], linha["chave_p256dh"], linha["chave_auth"]) == (
        ENDPOINT,
        "chave-p256dh",
        "segredo",
    )
    assert (linha["user_agent"], linha["ativa"], linha["criada_em"]) == (
        "Firefox no Linux",
        1,
        "2026-12-07T12:00:00Z",
    )
    conn.execute("UPDATE push_assinatura SET ativa = 0, falhas_consecutivas = 4")

    novo = {"endpoint": ENDPOINT, "keys": {"p256dh": "outra", "auth": "outro"}}
    assert c.post("/push/assinaturas", json=novo).status_code == 201
    (linha2,) = _linhas(conn)
    assert linha2["id"] == linha["id"]
    assert (linha2["chave_p256dh"], linha2["chave_auth"], linha2["user_agent"]) == (
        "outra",
        "outro",
        None,
    )
    assert (linha2["ativa"], linha2["falhas_consecutivas"]) == (1, 0)


@pytest.mark.parametrize(
    "corpo",
    [
        {"endpoint": ENDPOINT},
        {"endpoint": ENDPOINT, "keys": {"p256dh": "x"}},
        {"endpoint": ENDPOINT, "keys": {"p256dh": "", "auth": "y"}},
        {**CORPO, "endpoint": "http://push.servico.test/abc"},
        {**CORPO, "endpoint": ""},
    ],
)
def test_inscricao_invalida_e_422(
    cliente: Cliente, conn: sqlite3.Connection, corpo: dict[str, Any]
) -> None:
    assert cliente(CanalFalso()).post("/push/assinaturas", json=corpo).status_code == 422
    assert _linhas(conn) == []


def test_desinscrever_desativa_e_endpoint_desconhecido_e_204(
    cliente: Cliente, conn: sqlite3.Connection
) -> None:
    c = cliente(CanalFalso())
    c.post("/push/assinaturas", json=CORPO)
    r = c.request("DELETE", "/push/assinaturas", json={"endpoint": ENDPOINT})
    assert (r.status_code, r.content) == (204, b"")
    assert [a.ativa for a in listar_assinaturas(conn, so_ativas=False)] == [False]
    desconhecido = {"endpoint": "https://push.servico.test/nao-existe"}
    assert c.request("DELETE", "/push/assinaturas", json=desconhecido).status_code == 204


def test_teste_envia_a_todas_as_ativas(cliente: Cliente, conn: sqlite3.Connection) -> None:
    morta = "https://push.servico.test/morta"
    canal = CanalFalso({morta: ResultadoEnvio(ok=False, status_http=410)})
    c = cliente(canal)
    c.post("/push/assinaturas", json=CORPO)
    c.post("/push/assinaturas", json={**CORPO, "endpoint": morta})
    c.post("/push/assinaturas", json={**CORPO, "endpoint": "https://push.servico.test/saiu"})
    c.request("DELETE", "/push/assinaturas", json={"endpoint": "https://push.servico.test/saiu"})

    r = c.post("/push/teste")
    assert (r.status_code, r.json()) == (200, {"enviadas": 1, "falhas": 1})
    assert [i.endpoint for i, _ in canal.envios] == [ENDPOINT, morta]
    assert canal.envios[0][1].como_dict()["data"] == {"url": "/", "type": "teste"}
    assert [a.endpoint for a in listar_assinaturas(conn)] == [ENDPOINT]  # 410 desativou
    assert c.post("/push/teste").json() == {"enviadas": 1, "falhas": 0}


def test_servir_monta_o_notificador_da_configuracao(
    conn: sqlite3.Connection, caminho_banco: Path
) -> None:
    privada, publica = gerar_par_vapid()
    com_chave = Config(
        db_path=caminho_banco,
        api_token=TOKEN,
        scheduler_enabled=False,
        vapid_private_key=privada,
        vapid_subject="mailto:voce@exemplo.com",
    )
    with TestClient(create_app(com_chave)) as c:
        r = c.get("/push/chave", headers=AUTH)
        assert (r.status_code, r.json()) == (200, {"chave_publica": publica})
    sem_chave = Config(db_path=caminho_banco, api_token=TOKEN, scheduler_enabled=False)
    with TestClient(create_app(sem_chave)) as c:
        assert c.get("/push/chave", headers=AUTH).status_code == 503
