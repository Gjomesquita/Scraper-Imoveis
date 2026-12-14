"""O que as rotas usam, guardado em ``app.state.recursos`` pelo ``lifespan``."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime

from fastapi import HTTPException, Request
from scraper_engine import VerticalRegistrada, descobrir_vertical

from scraper_platform.agendador import Agendador
from scraper_platform.notificacoes import Notificador
from scraper_platform.tempo import agora_utc


@dataclass
class Recursos:
    """A conexão do laço, o agendador (se ligado neste processo, D111 item 1), a descoberta
    da vertical (entry point, D55; os testes injetam uma de brinquedo) e o notificador (D124;
    ``None`` ou sem canal = push desligado)."""

    conn: sqlite3.Connection
    agendador: Agendador | None = None
    resolver_vertical: Callable[[str], VerticalRegistrada] = field(default=descobrir_vertical)
    agora: Callable[[], datetime] = field(default=agora_utc)
    notificador: Notificador | None = None


def recursos(request: Request) -> Recursos:
    """Dependência das rotas; 503 se o ``lifespan`` ainda não abriu o banco."""
    r: Recursos | None = getattr(request.app.state, "recursos", None)
    if r is None:
        raise HTTPException(503, "a API ainda não abriu o banco")
    return r
