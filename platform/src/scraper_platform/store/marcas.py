"""Favorito e exclusão, escopados por monitoramento (I9, C5)."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from scraper_platform.db.conexao import transacao
from scraper_platform.tempo import iso_z

MOTIVOS_EXCLUSAO = ("encerrado", "descartado")


def _confere_presenca(conn: sqlite3.Connection, monitoramento_id: int, anuncio_id: int) -> None:
    achou = conn.execute(
        "SELECT 1 FROM presenca WHERE monitoramento_id = ? AND anuncio_id = ?",
        (monitoramento_id, anuncio_id),
    ).fetchone()
    if achou is None:
        raise LookupError(
            f"o anúncio {anuncio_id} nunca apareceu no monitoramento {monitoramento_id}"
        )


def _limpa_se_vazia(conn: sqlite3.Connection, monitoramento_id: int, anuncio_id: int) -> None:
    conn.execute(
        "DELETE FROM marca_anuncio WHERE monitoramento_id = ? AND anuncio_id = ?"
        " AND favorito = 0 AND excluido = 0",
        (monitoramento_id, anuncio_id),
    )


def marcar_favorito(
    conn: sqlite3.Connection,
    monitoramento_id: int,
    anuncio_id: int,
    favorito: bool,
    *,
    agora: datetime,
) -> None:
    """Liga ou desliga o favorito só neste monitoramento. A linha só existe se houver marcação."""
    with transacao(conn):
        _confere_presenca(conn, monitoramento_id, anuncio_id)
        conn.execute(
            "INSERT INTO marca_anuncio (monitoramento_id, anuncio_id, favorito, favorito_em)"
            " VALUES (?, ?, ?, ?) ON CONFLICT(monitoramento_id, anuncio_id) DO UPDATE SET"
            " favorito = excluded.favorito, favorito_em = excluded.favorito_em",
            (monitoramento_id, anuncio_id, int(favorito), iso_z(agora) if favorito else None),
        )
        _limpa_se_vazia(conn, monitoramento_id, anuncio_id)


def marcar_exclusao(
    conn: sqlite3.Connection,
    monitoramento_id: int,
    anuncio_id: int,
    excluido: bool,
    *,
    agora: datetime,
    motivo: str | None = None,
) -> None:
    """Exclui (com ``motivo``) ou desfaz a exclusão neste monitoramento.

    ``encerrado``: o anúncio saiu do ar; a exclusão se desfaz quando ele reaparece depois de uma
    ausência. ``descartado``: não interessa; nunca se desfaz sozinha. O motivo é obrigatório
    ao excluir.
    """
    if excluido and motivo not in MOTIVOS_EXCLUSAO:
        raise ValueError(f"motivo de exclusão inválido: {motivo!r} (use {MOTIVOS_EXCLUSAO})")
    with transacao(conn):
        _confere_presenca(conn, monitoramento_id, anuncio_id)
        conn.execute(
            "INSERT INTO marca_anuncio (monitoramento_id, anuncio_id, excluido, excluido_em,"
            " motivo_exclusao) VALUES (?, ?, ?, ?, ?)"
            " ON CONFLICT(monitoramento_id, anuncio_id) DO UPDATE SET excluido = excluded.excluido,"
            " excluido_em = excluded.excluido_em, motivo_exclusao = excluded.motivo_exclusao",
            (
                monitoramento_id,
                anuncio_id,
                int(excluido),
                iso_z(agora) if excluido else None,
                motivo if excluido else None,
            ),
        )
        _limpa_se_vazia(conn, monitoramento_id, anuncio_id)
