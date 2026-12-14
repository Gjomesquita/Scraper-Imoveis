"""Runner de migrações (D103, itens 5 e 6; estudo S3, seção 5).

Arquivos ``NNNN_nome.sql`` numerados sem buracos a partir de 0001. A tabela ``schema_version``
é criada só aqui, antes de qualquer migração. Cada migração roda numa transação (o DDL do
SQLite é transacional) e guarda o checksum do arquivo; uma migração já aplicada e depois
editada é recusada. Antes de migrar um banco que já tem histórico, faz ``VACUUM INTO``.
"""

from __future__ import annotations

import hashlib
import re
import sqlite3
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from scraper_platform.db.conexao import confere_versao_sqlite
from scraper_platform.tempo import iso_z

#: Pasta das migrações que vão no pacote (D103, item 6).
DIRETORIO_MIGRACOES = Path(__file__).resolve().parent.parent / "migrations"

_NOME = re.compile(r"^(\d{4})_([a-z0-9_]+)\.sql$")

_CRIA_SCHEMA_VERSION = """
CREATE TABLE IF NOT EXISTS schema_version (
    versao      INTEGER PRIMARY KEY,
    nome        TEXT NOT NULL,
    checksum    TEXT NOT NULL,
    aplicado_em TEXT NOT NULL CHECK (aplicado_em GLOB '????-??-??T??:??:??Z'
        AND strftime('%Y-%m-%dT%H:%M:%SZ', aplicado_em) = aplicado_em)
) STRICT
"""


class MigracaoErro(RuntimeError):
    """Migração inválida, editada depois de aplicada, ou banco mais novo que o código."""


@dataclass(frozen=True)
class Migracao:
    versao: int
    nome: str
    caminho: Path
    sql: str
    checksum: str


def checksum_sql(conteudo: bytes) -> str:
    """SHA-256 do arquivo com fim de linha normalizado (``git`` no Windows troca ``\\n``)."""
    return hashlib.sha256(conteudo.replace(b"\r\n", b"\n")).hexdigest()


def listar_migracoes(diretorio: Path | None = None) -> list[Migracao]:
    pasta = diretorio if diretorio is not None else DIRETORIO_MIGRACOES
    achadas: list[Migracao] = []
    for arquivo in sorted(pasta.glob("*.sql")):
        casou = _NOME.match(arquivo.name)
        if casou is None:
            raise MigracaoErro(f"nome de migração inválido: {arquivo.name}")
        bruto = arquivo.read_bytes()
        achadas.append(
            Migracao(
                versao=int(casou.group(1)),
                nome=casou.group(2),
                caminho=arquivo,
                sql=bruto.decode("utf-8").replace("\r\n", "\n"),
                checksum=checksum_sql(bruto),
            )
        )
    for esperado, migracao in enumerate(achadas, start=1):
        if migracao.versao != esperado:
            raise MigracaoErro(
                f"numeração com buraco ou repetida em {migracao.caminho.name} "
                f"(esperado {esperado:04d})"
            )
    return achadas


def _caminho_do_banco(conn: sqlite3.Connection) -> Path | None:
    for linha in conn.execute("PRAGMA database_list"):
        if linha["name"] == "main":
            return Path(linha["file"]) if linha["file"] else None
    return None  # pragma: no cover


def _destino_do_backup(banco: Path, versao: int, agora: datetime) -> Path:
    """Nome novo e livre: um backup antigo nunca é reaproveitado nem sobrescrito."""
    base = f"{banco.name}.pre-{versao:04d}.{iso_z(agora).replace(':', '').replace('-', '')}"
    candidato = banco.with_name(f"{base}.bak")
    contador = 1
    while candidato.exists():
        candidato = banco.with_name(f"{base}-{contador}.bak")
        contador += 1
    return candidato


def migrar(
    conn: sqlite3.Connection,
    *,
    agora: datetime,
    diretorio: Path | None = None,
    caminho_banco: Path | None = None,
) -> list[int]:
    """Aplica as migrações pendentes e devolve as versões aplicadas (vazio se já estava em dia).

    Idempotente. Levanta ``MigracaoErro`` se uma migração aplicada foi editada, se o banco tem
    versão que o código não conhece ou se uma migração falha (nesse caso o banco fica como estava).
    """
    confere_versao_sqlite()
    migracoes = listar_migracoes(diretorio)
    conn.execute(_CRIA_SCHEMA_VERSION)
    aplicadas = {
        int(r["versao"]): str(r["checksum"])
        for r in conn.execute("SELECT versao, checksum FROM schema_version")
    }
    conhecidas = {m.versao for m in migracoes}
    desconhecidas = sorted(set(aplicadas) - conhecidas)
    if desconhecidas:
        raise MigracaoErro(
            f"o banco tem a migração {desconhecidas[-1]:04d} que este código não conhece "
            "(banco mais novo que o código; downgrade não é suportado)"
        )
    for m in migracoes:
        if m.versao in aplicadas and aplicadas[m.versao] != m.checksum:
            raise MigracaoErro(
                f"a migração {m.versao:04d} já foi aplicada e foi editada (checksum diferente)"
            )
    pendentes = [m for m in migracoes if m.versao not in aplicadas]
    if not pendentes:
        return []

    banco = caminho_banco if caminho_banco is not None else _caminho_do_banco(conn)
    if aplicadas and banco is not None:  # só banco com histórico; arquivo vazio não precisa
        destino = _destino_do_backup(banco, pendentes[0].versao, agora)
        conn.execute("VACUUM INTO ?", (str(destino),))

    novas: list[int] = []
    for m in pendentes:
        # `executescript` faz COMMIT antes de rodar: o BEGIN e o COMMIT vão dentro do script.
        script = (
            f"BEGIN IMMEDIATE;\n{m.sql}\n"
            "INSERT INTO schema_version (versao, nome, checksum, aplicado_em) "
            f"VALUES ({m.versao}, '{m.nome}', '{m.checksum}', '{iso_z(agora)}');\nCOMMIT;"
        )
        try:
            conn.executescript(script)
        except sqlite3.Error as exc:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise MigracaoErro(f"falha na migração {m.versao:04d}: {exc}") from exc
        novas.append(m.versao)
    return novas


def versao_atual(conn: sqlite3.Connection) -> int:
    """Maior versão aplicada (0 se o banco ainda não foi migrado)."""
    existe = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='schema_version'"
    ).fetchone()
    if existe is None:
        return 0
    return int(conn.execute("SELECT COALESCE(MAX(versao), 0) FROM schema_version").fetchone()[0])
