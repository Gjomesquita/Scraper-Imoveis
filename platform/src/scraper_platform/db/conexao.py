"""Conexão SQLite da plataforma (D103, item 5): API síncrona, WAL, chaves estrangeiras ligadas."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

#: Versão mínima do SQLite: tabelas ``STRICT`` e colunas geradas exigem 3.37.
SQLITE_MINIMO: tuple[int, int, int] = (3, 37, 0)

BUSY_TIMEOUT_MS = 5000


class SqliteAntigoErro(RuntimeError):
    """O SQLite da máquina é mais antigo que o mínimo exigido pelo modelo de dados."""


def confere_versao_sqlite(versao: tuple[int, int, int] | None = None) -> None:
    """Recusa SQLite abaixo de 3.37. ``versao`` existe para os testes."""
    atual = versao if versao is not None else sqlite3.sqlite_version_info
    if tuple(atual) < SQLITE_MINIMO:
        minimo = ".".join(map(str, SQLITE_MINIMO))
        achada = ".".join(map(str, atual))
        raise SqliteAntigoErro(f"SQLite {achada} é antigo demais: o modelo exige {minimo} ou mais")


def abrir(
    caminho: str | Path,
    *,
    somente_leitura: bool = False,
    busy_timeout_ms: int = BUSY_TIMEOUT_MS,
) -> sqlite3.Connection:
    """Abre uma conexão com as configurações do produto.

    ``isolation_level=None`` deixa as transações manuais (``transacao``); ``Row`` permite
    ler colunas por nome. ``check_same_thread=False`` porque a API é síncrona e a S7 e a S8
    a chamam com ``asyncio.to_thread``: use uma conexão por vez, nunca duas threads juntas.
    """
    confere_versao_sqlite()
    conn = sqlite3.connect(
        str(caminho),
        isolation_level=None,
        timeout=busy_timeout_ms / 1000,
        check_same_thread=False,
    )
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    if conn.execute("PRAGMA foreign_keys").fetchone()[0] != 1:  # pragma: no cover - defensivo
        conn.close()
        raise RuntimeError("não foi possível ligar PRAGMA foreign_keys")
    conn.execute(f"PRAGMA busy_timeout={int(busy_timeout_ms)}")
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    if somente_leitura:
        conn.execute("PRAGMA query_only=ON")
    return conn


@contextmanager
def transacao(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """``BEGIN IMMEDIATE`` ... ``COMMIT``; ``ROLLBACK`` se o bloco levantar.

    ``IMMEDIATE`` toma a trava de escrita antes de qualquer leitura, então a decisão
    "novo ou já visto" nunca é tomada sobre dado que outro escritor está mudando.
    Não aninha: use ``SAVEPOINT`` dentro do bloco.
    """
    if conn.in_transaction:
        raise RuntimeError("já existe uma transação aberta nesta conexão")
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except BaseException:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    else:
        conn.execute("COMMIT")
