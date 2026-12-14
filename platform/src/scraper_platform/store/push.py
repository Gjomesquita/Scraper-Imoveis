"""Inscrições de push (``push_assinatura``, dicionário 4.9; D124).

Mesmo ``endpoint`` atualiza as chaves e reativa; desinscrever desativa (``ativa = 0``), não
apaga. Resultado de envio (D124 item 8): sucesso zera ``falhas_consecutivas`` e grava
``ultimo_envio_ok_em``; 404 ou 410 desativa; outra falha soma ``falhas_consecutivas``.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime

from scraper_platform.tempo import iso_z


@dataclass(frozen=True)
class AssinaturaPush:
    id: int
    endpoint: str
    chave_p256dh: str
    chave_auth: str
    user_agent: str | None
    ativa: bool
    falhas_consecutivas: int
    criada_em: str
    ultimo_envio_ok_em: str | None


def salvar_assinatura(
    conn: sqlite3.Connection,
    endpoint: str,
    chave_p256dh: str,
    chave_auth: str,
    user_agent: str | None,
    *,
    agora: datetime,
) -> int:
    """Cria a inscrição ou, com o mesmo ``endpoint``, troca as chaves, o ``user_agent`` e a
    reativa (zerando ``falhas_consecutivas``); ``criada_em`` fica a original. Devolve o ``id``."""
    linha = conn.execute(
        "INSERT INTO push_assinatura (endpoint, chave_p256dh, chave_auth, user_agent, criada_em)"
        " VALUES (?, ?, ?, ?, ?)"
        " ON CONFLICT(endpoint) DO UPDATE SET chave_p256dh = excluded.chave_p256dh,"
        " chave_auth = excluded.chave_auth, user_agent = excluded.user_agent, ativa = 1,"
        " falhas_consecutivas = 0 RETURNING id",
        (endpoint, chave_p256dh, chave_auth, user_agent, iso_z(agora)),
    ).fetchone()
    return int(linha[0])


def desativar_assinatura(conn: sqlite3.Connection, endpoint: str) -> bool:
    """Desativa a inscrição do ``endpoint``; ``False`` se ele não existe."""
    cursor = conn.execute("UPDATE push_assinatura SET ativa = 0 WHERE endpoint = ?", (endpoint,))
    return cursor.rowcount > 0


def listar_assinaturas(conn: sqlite3.Connection, *, so_ativas: bool = True) -> list[AssinaturaPush]:
    consulta = (
        "SELECT id, endpoint, chave_p256dh, chave_auth, user_agent, ativa, falhas_consecutivas,"
        " criada_em, ultimo_envio_ok_em FROM push_assinatura"
    )
    if so_ativas:
        consulta += " WHERE ativa = 1"
    return [
        AssinaturaPush(
            id=int(r["id"]),
            endpoint=r["endpoint"],
            chave_p256dh=r["chave_p256dh"],
            chave_auth=r["chave_auth"],
            user_agent=r["user_agent"],
            ativa=bool(r["ativa"]),
            falhas_consecutivas=int(r["falhas_consecutivas"]),
            criada_em=r["criada_em"],
            ultimo_envio_ok_em=r["ultimo_envio_ok_em"],
        )
        for r in conn.execute(consulta + " ORDER BY id")
    ]


def registrar_envio(
    conn: sqlite3.Connection,
    assinatura_id: int,
    *,
    ok: bool,
    inscricao_morta: bool,
    agora: datetime,
) -> None:
    """Grava o desfecho de um envio (D124 item 8)."""
    if ok:
        conn.execute(
            "UPDATE push_assinatura SET falhas_consecutivas = 0, ultimo_envio_ok_em = ?"
            " WHERE id = ?",
            (iso_z(agora), assinatura_id),
        )
    elif inscricao_morta:
        conn.execute("UPDATE push_assinatura SET ativa = 0 WHERE id = ?", (assinatura_id,))
    else:
        conn.execute(
            "UPDATE push_assinatura SET falhas_consecutivas = falhas_consecutivas + 1 WHERE id = ?",
            (assinatura_id,),
        )
