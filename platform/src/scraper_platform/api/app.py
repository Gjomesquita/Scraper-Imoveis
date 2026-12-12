"""``create_app(config)``: a aplicação FastAPI da plataforma (S8, D111, D112).

Nada é criado na importação: a conexão, o agendador e as rotas nascem em ``create_app`` e no
``lifespan`` (issue 26 do ``05``). Dois modos:

- **``servir``** (``recursos`` omitido): o ``lifespan`` abre o banco de ``config.db_path``,
  recusa banco fora da última migração e, com ``scheduler_enabled``, hospeda o ``Agendador`` no
  mesmo laço de eventos (D111 item 1);
- **testes** (``recursos`` dado): usa a conexão e o agendador (ou nenhum) injetados.

Todas as rotas são ``async def`` e rodam no laço do processo: a conexão SQLite e o
``HealthStore`` do agendador são usados só por esse laço (D107 item 1), e a API não abre outra
thread para o banco.

Autenticação (D112 itens 2 e 3): ``Authorization: Bearer <token>`` comparado com
``secrets.compare_digest``; sem token ou com token errado, 401 em tudo menos ``/health``,
inclusive ``/openapi.json``; não há ``/docs`` nem ``/redoc`` (D113 item 1). CORS só para
``config.cors_origins`` (D112 item 4); o CORS fica por fora da autenticação, para responder ao
*preflight* e marcar também os 401.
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
from scraper_platform.api.recursos import Recursos
from scraper_platform.config import Config, confere_token
from scraper_platform.db import abrir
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


@asynccontextmanager
async def _recursos_do_processo(config: Config) -> AsyncIterator[Recursos]:
    """Modo ``servir``: abre o banco e, se ligado, hospeda o agendador (D111 item 1)."""
    conn = abrir(config.db_path)
    try:
        confere_banco_migrado(conn)
        if not config.scheduler_enabled:
            log.info("API no ar sem agendador (IMOVEIS_SCHEDULER_ENABLED=false)")
            yield Recursos(conn)
            return
        escalonador = criar_escalonador()
        agendador = Agendador(conn, escalonador, store=SqliteHealthStore(conn))
        r = agendador.iniciar()
        escalonador.start()
        log.info("API no ar com o agendador: %d monitoramento(s) agendado(s)", len(r.criados))
        try:
            yield Recursos(conn, agendador)
        finally:
            await agendador.encerrar_manuais()
            escalonador.shutdown(wait=False)
    finally:
        conn.close()


def create_app(config: Config, *, recursos: Recursos | None = None) -> FastAPI:
    """Monta a aplicação. ``recursos`` omitido: o ``lifespan`` abre banco e agendador."""
    confere_token(config.api_token)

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

    # A ordem importa: o último adicionado é o mais externo. O CORS por fora responde ao
    # preflight (que não leva token) e põe os cabeçalhos também nos 401.
    app.add_middleware(ExigeToken, token=config.api_token, abertos=CAMINHOS_ABERTOS)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(config.cors_origins),
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type"],
    )
    return app
