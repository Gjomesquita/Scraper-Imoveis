"""Catálogo: ``vertical``, ``dominio``, ``fonte`` e ``tipo_imovel`` (D37).

A fonte de verdade é o arquivo (schema da vertical, YAML da fonte); o banco guarda o espelho
e os hashes. Ler a spec e calcular os hashes é da integração: aqui entram dados simples.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime

from scraper_platform.db.conexao import transacao
from scraper_platform.tempo import iso_z


@dataclass(frozen=True)
class VerticalCatalogo:
    slug: str
    nome: str
    schema_versao: int
    schema_hash: str  # sha256 hexadecimal minúsculo do arquivo de schema


@dataclass(frozen=True)
class FonteCatalogo:
    slug: str
    nome: str
    dominio_host: str
    url_base: str
    spec_arquivo: str  # relativo à pasta de specs
    spec_hash: str  # sha256 hexadecimal minúsculo do YAML
    robots_policy: str = "strict"
    spec_verificada_em: str | None = None  # AAAA-MM-DD (last_verified da spec)


@dataclass(frozen=True)
class TipoImovelCatalogo:
    slug: str
    nome: str


@dataclass(frozen=True)
class CatalogoSincronizado:
    vertical_id: int
    fonte_ids: dict[str, int]
    #: Fontes cujo ``spec_hash`` mudou (ou que são novas) nesta sincronização.
    fontes_alteradas: list[str] = field(default_factory=list)
    #: ``True`` se o ``schema_hash`` da vertical mudou (ou a vertical é nova).
    vertical_alterada: bool = False


def sincronizar_catalogo(
    conn: sqlite3.Connection,
    vertical: VerticalCatalogo,
    fontes: Sequence[FonteCatalogo],
    tipos_imovel: Sequence[TipoImovelCatalogo] = (),
    *,
    agora: datetime,
) -> CatalogoSincronizado:
    """Upsert de vertical, domínios, fontes e tipos de imóvel, numa transação.

    Idempotente. Mudança de ``spec_hash``/``schema_hash`` atualiza a linha (e as verificações
    passam a gravar o hash novo, o que zera a contagem de sumiço, D98). Fonte que já existe
    não troca de vertical (o banco recusa). Fonte ausente da lista não é apagada nem desativada.
    ``fonte.ativa`` nunca muda aqui: fonte nova nasce ativa e a existente fica como está
    (D105 item 2); ligar e desligar é ``definir_fonte_ativa``.
    """
    t = iso_z(agora)
    with transacao(conn):
        anterior = conn.execute(
            "SELECT schema_hash FROM vertical WHERE slug = ?", (vertical.slug,)
        ).fetchone()
        conn.execute(
            "INSERT INTO vertical (slug, nome, schema_versao, schema_hash, criado_em,"
            " atualizado_em) VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(slug) DO UPDATE SET"
            " nome = excluded.nome,"
            " schema_versao = excluded.schema_versao, schema_hash = excluded.schema_hash,"
            " atualizado_em = CASE WHEN vertical.nome IS excluded.nome"
            " AND vertical.schema_versao IS excluded.schema_versao"
            " AND vertical.schema_hash IS excluded.schema_hash"
            " THEN vertical.atualizado_em ELSE excluded.atualizado_em END",
            (vertical.slug, vertical.nome, vertical.schema_versao, vertical.schema_hash, t, t),
        )
        vertical_id = int(
            conn.execute("SELECT id FROM vertical WHERE slug = ?", (vertical.slug,)).fetchone()[0]
        )
        for tipo in tipos_imovel:
            conn.execute(
                "INSERT INTO tipo_imovel (slug, nome) VALUES (?, ?)"
                " ON CONFLICT(slug) DO UPDATE SET nome = excluded.nome",
                (tipo.slug, tipo.nome),
            )
        fonte_ids: dict[str, int] = {}
        alteradas: list[str] = []
        for f in fontes:
            antes = conn.execute("SELECT spec_hash FROM fonte WHERE slug = ?", (f.slug,)).fetchone()
            conn.execute(
                "INSERT INTO dominio (host, atualizado_em) VALUES (?, ?)"
                " ON CONFLICT(host) DO NOTHING",
                (f.dominio_host, t),
            )
            conn.execute(
                "INSERT INTO fonte (slug, vertical_id, dominio_id, nome, url_base, spec_arquivo,"
                " spec_hash, robots_policy, spec_verificada_em, ativa, criado_em, atualizado_em)"
                " VALUES (?, ?, (SELECT id FROM dominio WHERE host = ?), ?, ?, ?, ?, ?, ?, 1, ?, ?)"
                " ON CONFLICT(slug) DO UPDATE SET vertical_id = excluded.vertical_id,"
                " dominio_id = excluded.dominio_id, nome = excluded.nome,"
                " url_base = excluded.url_base, spec_arquivo = excluded.spec_arquivo,"
                " spec_hash = excluded.spec_hash, robots_policy = excluded.robots_policy,"
                " spec_verificada_em = excluded.spec_verificada_em,"
                " atualizado_em = excluded.atualizado_em",
                (
                    f.slug,
                    vertical_id,
                    f.dominio_host,
                    f.nome,
                    f.url_base,
                    f.spec_arquivo,
                    f.spec_hash,
                    f.robots_policy,
                    f.spec_verificada_em,
                    t,
                    t,
                ),
            )
            fonte_ids[f.slug] = int(
                conn.execute("SELECT id FROM fonte WHERE slug = ?", (f.slug,)).fetchone()[0]
            )
            if antes is None or antes["spec_hash"] != f.spec_hash:
                alteradas.append(f.slug)
    return CatalogoSincronizado(
        vertical_id=vertical_id,
        fonte_ids=fonte_ids,
        fontes_alteradas=alteradas,
        vertical_alterada=anterior is None or anterior["schema_hash"] != vertical.schema_hash,
    )


def definir_fonte_ativa(
    conn: sqlite3.Connection, slug: str, ativa: bool, *, agora: datetime
) -> bool:
    """Liga ou desliga uma fonte (D105 item 2); devolve ``True`` se o valor mudou.

    Fonte inativa não roda em nenhum monitoramento (D101 item 4), nem quando escolhida
    explicitamente. ``LookupError`` se a fonte não está no catálogo.
    """
    with transacao(conn):
        linha = conn.execute("SELECT ativa FROM fonte WHERE slug = ?", (slug,)).fetchone()
        if linha is None:
            raise LookupError(f"fonte {slug!r} não está no catálogo")
        if bool(linha["ativa"]) == ativa:
            return False
        conn.execute(
            "UPDATE fonte SET ativa = ?, atualizado_em = ? WHERE slug = ?",
            (int(ativa), iso_z(agora), slug),
        )
        return True


def fonte_id_por_slug(conn: sqlite3.Connection, slug: str) -> int:
    linha = conn.execute("SELECT id FROM fonte WHERE slug = ?", (slug,)).fetchone()
    if linha is None:
        raise LookupError(f"fonte {slug!r} não está no catálogo")
    return int(linha[0])


def listar_verticais(conn: sqlite3.Connection) -> list[dict[str, object]]:
    """Verticais do catálogo com as fontes (slug, nome e ``ativa``), em ordem de slug."""
    verticais: list[dict[str, object]] = []
    for v in conn.execute("SELECT id, slug, nome FROM vertical ORDER BY slug"):
        fontes = [
            {"slug": f["slug"], "nome": f["nome"], "ativa": bool(f["ativa"])}
            for f in conn.execute(
                "SELECT slug, nome, ativa FROM fonte WHERE vertical_id = ? ORDER BY slug",
                (v["id"],),
            )
        ]
        verticais.append({"slug": v["slug"], "nome": v["nome"], "fontes": fontes})
    return verticais
