"""Acesso ao SQLite: conexão e migrações (D103)."""

from scraper_platform.db.conexao import (
    SQLITE_MINIMO,
    SqliteAntigoErro,
    abrir,
    confere_versao_sqlite,
    transacao,
)
from scraper_platform.db.migracoes import (
    DIRETORIO_MIGRACOES,
    MigracaoErro,
    listar_migracoes,
    migrar,
    versao_atual,
)

__all__ = [
    "DIRETORIO_MIGRACOES",
    "SQLITE_MINIMO",
    "MigracaoErro",
    "SqliteAntigoErro",
    "abrir",
    "confere_versao_sqlite",
    "listar_migracoes",
    "migrar",
    "transacao",
    "versao_atual",
]
