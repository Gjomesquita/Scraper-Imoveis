"""Retenção como funções, sem agendar (D103, item 4; estudo S3, 6.4).

Prazos: anúncios sem favorito em nenhum monitoramento e não vistos há 365 dias; eventos já
vistos há 90 dias; ``requisicao_log`` de 30 dias. ``verificacao`` não é podada no MVP: o
sumiço depende da sequência dos ids.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime

from scraper_platform.db.conexao import transacao
from scraper_platform.tempo import menos_dias

DIAS_ANUNCIOS = 365
DIAS_EVENTOS_VISTOS = 90
DIAS_REQUISICAO_LOG = 30


@dataclass(frozen=True)
class ResultadoRetencao:
    anuncios: int
    eventos: int
    requisicoes: int


def reter_anuncios(conn: sqlite3.Connection, *, agora: datetime, dias: int = DIAS_ANUNCIOS) -> int:
    """Apaga anúncios não vistos há mais de ``dias`` e sem favorito; a cascata leva ofertas,
    presenças, marcas e eventos deles. Devolve quantos anúncios foram apagados."""
    corte = menos_dias(agora, dias)
    with transacao(conn):
        return conn.execute(
            "DELETE FROM anuncio WHERE ultimo_visto < ? AND NOT EXISTS"
            " (SELECT 1 FROM marca_anuncio m WHERE m.anuncio_id = anuncio.id AND m.favorito = 1)",
            (corte,),
        ).rowcount


def reter_eventos_vistos(
    conn: sqlite3.Connection, *, agora: datetime, dias: int = DIAS_EVENTOS_VISTOS
) -> int:
    corte = menos_dias(agora, dias)
    with transacao(conn):
        return conn.execute(
            "DELETE FROM evento WHERE vista_em IS NOT NULL AND vista_em < ?", (corte,)
        ).rowcount


def reter_requisicao_log(
    conn: sqlite3.Connection, *, agora: datetime, dias: int = DIAS_REQUISICAO_LOG
) -> int:
    corte = menos_dias(agora, dias)
    with transacao(conn):
        return conn.execute("DELETE FROM requisicao_log WHERE em < ?", (corte,)).rowcount


def aplicar_retencao(conn: sqlite3.Connection, *, agora: datetime) -> ResultadoRetencao:
    """As três retenções, cada uma na sua transação (quem chama decide quando)."""
    return ResultadoRetencao(
        anuncios=reter_anuncios(conn, agora=agora),
        eventos=reter_eventos_vistos(conn, agora=agora),
        requisicoes=reter_requisicao_log(conn, agora=agora),
    )
