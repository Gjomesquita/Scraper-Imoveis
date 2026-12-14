"""``create_app(config)``: a aplicação FastAPI da plataforma (S8, D111, D112).

Nada é criado na importação: a conexão, o agendador e as rotas nascem em ``create_app`` e no
``lifespan`` (issue 26 do ``05``). Dois modos:

- **``servir``** (``recursos`` omitido): o ``lifespan`` abre o banco de ``config.db_path``,
  recusa banco fora da última migração, monta o ``Notificador`` (D124; sem chave VAPID, push
  desligado) e, com ``scheduler_enabled``, hospeda o ``Agendador`` no mesmo laço de eventos
  (D111 item 1), com o aviso de disjuntor aberto ligado ao ``HealthStore``;
- **testes** (``recursos`` dado): usa a conexão e o agendador (ou nenhum) injetados.

Todas as rotas são ``async def`` e rodam no laço do processo: a conexão SQLite e o
``HealthStore`` do agendador são usados só por esse laço (D107 item 1), e a API não abre outra
thread para o banco.

Autenticação (D112 itens 2 e 3): ``Authorization: Bearer <token>`` comparado com
``secrets.compare_digest``; sem token ou com token errado, 401 em tudo menos ``/health``,
inclusive ``/openapi.json``; não há ``/docs`` nem ``/redoc`` (D113 item 1). CORS só para
``config.cors_origins`` (D112 item 4); o CORS fica por fora da autenticação, para responder ao
*preflight* e marcar também os 401.

Com ``IMOVEIS_AUTH=desligada`` (D122), o lugar do token fica com ``SoDestaMaquina``: só
``Host`` desta máquina na porta configurada (barra a troca de DNS) e, quando há ``Origin``, só
as origens do CORS (barra pedidos disparados por outros sites); pedido sem ``Origin`` passa.
Esse filtro vale também para o ``/health``.

Com ``config.web_dir`` (``IMOVEIS_WEB_DIR``, D125 item 1), a API serve também o front compilado
em ``/``, depois das rotas; os arquivos do front ficam abertos, sem token (``api/front.py``).
Sem a variável, nenhum arquivo é servido.
"""

from __future__ import annotations

import logging
import secrets
import sqlite3
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from scraper_engine import ParamsError
from starlette.datastructures import Headers
from starlette.types import ASGIApp, Receive, Scope, Send

from scraper_platform import __version__
from scraper_platform.agendador import (
    Agendador,
    confere_banco_migrado,
    criar_escalonador,
)
from scraper_platform.api import rotas
from scraper_platform.api.front import FrontEstatico, caminhos_do_front
from scraper_platform.api.recursos import Recursos
from scraper_platform.config import Config, confere_autenticacao, confere_web
from scraper_platform.db import abrir
from scraper_platform.notificacoes import Notificador
from scraper_platform.store import SqliteHealthStore

log = logging.getLogger("scraper_platform.api")

#: Caminhos abertos, sem token (D112 item 3).
CAMINHOS_ABERTOS = frozenset({"/health"})


class ExigeToken:
    """Middleware ASGI: 401 sem ``Authorization: Bearer`` igual ao token (D112 item 2)."""

    def __init__(self, app: ASGIApp, *, token: str, abertos: frozenset[str]) -> None:
        self.app = app
        self._token = token.encode()
        self._abertos = abertos

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "lifespan" or scope.get("path") in self._abertos:
            await self.app(scope, receive, send)
            return
        esquema, _, valor = Headers(scope=scope).get("authorization", "").partition(" ")
        if esquema.lower() == "bearer" and secrets.compare_digest(
            valor.strip().encode(), self._token
        ):
            await self.app(scope, receive, send)
            return
        if scope["type"] != "http":  # nenhuma rota de websocket; fecha sem responder
            await send({"type": "websocket.close", "code": 1008})
            return
        resposta = JSONResponse(
            {"detail": "token ausente ou inválido"},
            status_code=401,
            headers={"WWW-Authenticate": "Bearer"},
        )
        await resposta(scope, receive, send)


def hosts_desta_maquina(porta: int) -> frozenset[str]:
    """Valores aceitos no cabeçalho ``Host`` no modo ``desligada`` (D122 item 3)."""
    nomes = ("127.0.0.1", "localhost", "[::1]")
    aceitos = {f"{nome}:{porta}" for nome in nomes}
    if porta == 80:  # o navegador omite a porta padrão do http
        aceitos.update(nomes)
    return frozenset(aceitos)


def origens_desta_maquina(porta: int) -> frozenset[str]:
    """Origens do próprio app no modo ``desligada`` (D126 item 4): o front servido pela API
    manda ``Origin`` igual ao endereço dela."""
    return frozenset(f"http://{h}" for h in hosts_desta_maquina(porta))


class SoDestaMaquina:
    """Middleware ASGI do modo ``desligada`` (D122 item 3): 403 para ``Host`` de fora desta
    máquina ou ``Origin`` fora das origens do CORS; sem ``Origin``, o pedido passa."""

    def __init__(self, app: ASGIApp, *, hosts: frozenset[str], origens: frozenset[str]) -> None:
        self.app = app
        self._hosts = hosts
        self._origens = origens

    def _motivo(self, scope: Scope) -> str | None:
        cabecalhos = Headers(scope=scope)
        if cabecalhos.get("host", "").strip().lower() not in self._hosts:
            return "Host não aceito: a API sem token só atende esta máquina"
        origem = cabecalhos.get("origin")
        if origem is not None and origem.strip() not in self._origens:
            return "origem não aceita: fora de IMOVEIS_CORS_ORIGINS"
        return None

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "lifespan":
            await self.app(scope, receive, send)
            return
        motivo = self._motivo(scope)
        if motivo is None:
            await self.app(scope, receive, send)
            return
        if scope["type"] != "http":
            await send({"type": "websocket.close", "code": 1008})
            return
        await JSONResponse({"detail": motivo}, status_code=403)(scope, receive, send)


@asynccontextmanager
async def _recursos_do_processo(config: Config) -> AsyncIterator[Recursos]:
    """Modo ``servir``: abre o banco e, se ligado, hospeda o agendador (D111 item 1)."""
    conn = abrir(config.db_path)
    try:
        confere_banco_migrado(conn)
        notificador = Notificador.da_config(conn, config)
        if not config.scheduler_enabled:
            log.info("API no ar sem agendador (IMOVEIS_SCHEDULER_ENABLED=false)")
            yield Recursos(conn, notificador=notificador)
            return
        escalonador = criar_escalonador()
        agendador = Agendador(
            conn,
            escalonador,
            store=SqliteHealthStore(conn, ao_abrir_disjuntor=notificador.fonte_bloqueada),
            notificador=notificador,
        )
        r = agendador.iniciar()
        escalonador.start()
        log.info("API no ar com o agendador: %d monitoramento(s) agendado(s)", len(r.criados))
        try:
            yield Recursos(conn, agendador, notificador=notificador)
        finally:
            await agendador.encerrar_manuais()
            escalonador.shutdown(wait=False)
            await notificador.aguardar()
    finally:
        conn.close()


def create_app(config: Config, *, recursos: Recursos | None = None) -> FastAPI:
    """Monta a aplicação. ``recursos`` omitido: o ``lifespan`` abre banco e agendador."""
    confere_autenticacao(config)
    confere_web(config)
    if config.autenticacao == "desligada":
        log.warning(
            "IMOVEIS_AUTH=desligada: API sem token; só aceita pedidos desta máquina "
            "(Host local na porta %d; origens: a do app e as de IMOVEIS_CORS_ORIGINS)",
            config.port,
        )

    @asynccontextmanager
    async def vida(app: FastAPI) -> AsyncIterator[None]:
        if recursos is not None:
            app.state.recursos = recursos
            try:
                yield
            finally:
                if recursos.agendador is not None:
                    await recursos.agendador.encerrar_manuais()
            return
        async with _recursos_do_processo(config) as abertos:
            app.state.recursos = abertos
            yield

    app = FastAPI(
        title="Scraper Searcher",
        version=__version__,
        description="API da plataforma: monitoramentos, ofertas, verificações e busca avulsa.",
        lifespan=vida,
        # D113 item 1: o Swagger busca o /openapi.json sem o token; o esquema segue servido.
        docs_url=None,
        redoc_url=None,
    )
    if recursos is not None:
        app.state.recursos = recursos
    app.state.autenticacao = config.autenticacao  # o /health informa o modo (D122 item 4)

    @app.exception_handler(ParamsError)
    async def _params_invalidos(_: Request, exc: ParamsError) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, status_code=422)

    @app.exception_handler(sqlite3.IntegrityError)
    async def _restricao_do_banco(_: Request, exc: sqlite3.IntegrityError) -> JSONResponse:
        # D112 item 8: violação de CHECK (e de NOT NULL, gatilho) vira 422, não 500.
        return JSONResponse({"detail": f"recusado pelo banco: {exc}"}, status_code=422)

    app.include_router(rotas.aberto)
    app.include_router(rotas.verticais)
    app.include_router(rotas.monitoramentos)
    app.include_router(rotas.busca)
    app.include_router(rotas.push)
    abertos = CAMINHOS_ABERTOS
    if config.web_dir is not None:
        # D125 item 1: depois das rotas, para a API casar primeiro; arquivos do front abertos.
        app.mount("/", FrontEstatico(config.web_dir), name="web")
        abertos = abertos | caminhos_do_front(config.web_dir)

    # A ordem importa: o último adicionado é o mais externo. O CORS por fora responde ao
    # preflight (que não leva token) e põe os cabeçalhos também nos 401.
    if config.autenticacao == "token":
        app.add_middleware(ExigeToken, token=config.api_token, abertos=abertos)
    else:
        app.add_middleware(
            SoDestaMaquina,
            hosts=hosts_desta_maquina(config.port),
            origens=frozenset(config.cors_origins) | origens_desta_maquina(config.port),
        )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(config.cors_origins),
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type"],
    )
    return app
