"""Catálogo a partir das specs reais: liga o motor ao banco (D101, item 3).

A plataforma não importa verticais (D55): descobre a ``VerticalRegistrada`` pelo entry point,
lê o ``vertical.yaml`` e as specs das fontes (``pasta_specs`` e ``fontes``) e entrega os dados
simples ao ``sincronizar_catalogo`` do store.

De onde sai cada coisa:

- ``vertical.slug``: ``vertical:`` do ``vertical.yaml`` (igual ao nome do entry point);
- ``vertical.nome``: ``VerticalRegistrada.nome`` (cai no slug se vazio);
- ``vertical.schema_versao``: ``versao:`` do ``vertical.yaml``;
- ``vertical.schema_hash``: SHA-256 do ``vertical.yaml`` com fim de linha normalizado (D105);
- ``tipo_imovel``: valores do enum ``atributos.tipo_imovel`` do ``vertical.yaml`` (o ``nome`` é o
  slug com a inicial maiúscula, igual ao da migração); vazio se o schema não declara o enum;
- ``fonte.slug``/``nome``/``robots_policy``/``spec_verificada_em``: ``source``, ``name``,
  ``robots_policy`` e ``last_verified`` da spec;
- ``fonte.url_base``/``dominio_host``: ``base_url`` da raiz (ou do ``search``) e o host dela;
- ``fonte.spec_arquivo``: o nome em ``VerticalRegistrada.fontes`` (relativo a ``pasta_specs``);
- ``fonte.spec_hash``: SHA-256 do YAML da fonte com fim de linha normalizado (D105).
"""

from __future__ import annotations

import hashlib
import sqlite3
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

from scraper_engine import (
    SourceSpec,
    VerticalError,
    VerticalRegistrada,
    VerticalSpec,
    descobrir_vertical,
    load_spec,
    load_vertical,
)

from scraper_platform.store import (
    CatalogoSincronizado,
    FonteCatalogo,
    TipoImovelCatalogo,
    VerticalCatalogo,
    sincronizar_catalogo,
)


def hash_conteudo(conteudo: bytes) -> str:
    """SHA-256 hexadecimal minúsculo com fim de linha normalizado (CRLF -> LF, D105 item 1).

    A mesma normalização do checksum das migrações (``checksum_sql``): o checkout no Windows
    (CRLF) e no Linux (LF) dão o mesmo hash.
    """
    return hashlib.sha256(conteudo.replace(b"\r\n", b"\n")).hexdigest()


def hash_arquivo(caminho: Path) -> str:
    """``hash_conteudo`` dos bytes do arquivo (``spec_hash`` e ``schema_hash``, D101/D105)."""
    return hash_conteudo(caminho.read_bytes())


def pasta_de_specs(vertical: VerticalRegistrada) -> Path:
    """Pasta das specs da vertical; ``VerticalError`` se ela não registrou uma (D101)."""
    if vertical.pasta_specs is None:
        raise VerticalError("a vertical não registra pasta_specs: não há fontes a sincronizar")
    return vertical.pasta_specs


def url_base_da_spec(spec: SourceSpec) -> str:
    """``base_url`` da raiz da spec ou, na falta, a do bloco ``search``."""
    base = spec.base_url or (spec.search.base_url if spec.search is not None else None)
    if not base:
        raise VerticalError(f"spec {spec.source!r}: sem base_url (nem no search)")
    return base


def _tipos_imovel(schema: VerticalSpec) -> list[TipoImovelCatalogo]:
    campo = schema.atributos.get("tipo_imovel")
    if campo is None or campo.tipo != "enum" or not campo.valores:
        return []
    return [TipoImovelCatalogo(slug=v, nome=v.capitalize()) for v in campo.valores]


def sincronizar_catalogo_da_vertical(
    conn: sqlite3.Connection,
    nome_da_vertical: str,
    *,
    agora: datetime,
    vertical: VerticalRegistrada | None = None,
) -> CatalogoSincronizado:
    """Sincroniza ``vertical``, ``dominio``, ``fonte`` e ``tipo_imovel`` a partir dos arquivos.

    ``nome_da_vertical`` é o nome do entry point (D55); sem ``vertical``, ela é descoberta
    (``VerticalError`` se não estiver instalada). Idempotente: sem mudança nos arquivos, uma
    segunda chamada devolve ``fontes_alteradas`` vazio e ``vertical_alterada`` falso.

    A sincronização nunca muda ``fonte.ativa``: fonte nova entra ativa e a que já existe fica
    como está (D105 item 2); ligar e desligar é ``definir_fonte_ativa``.
    """
    registro = vertical if vertical is not None else descobrir_vertical(nome_da_vertical)
    pasta = pasta_de_specs(registro)
    schema = load_vertical(registro.vertical_yaml)
    if schema.vertical != nome_da_vertical:
        raise VerticalError(
            f"vertical {nome_da_vertical!r}: o vertical.yaml declara {schema.vertical!r}"
        )
    fontes: list[FonteCatalogo] = []
    for arquivo in registro.fontes:
        caminho = pasta / arquivo
        spec = load_spec(caminho)
        if spec.vertical != schema.vertical:
            raise VerticalError(
                f"spec {arquivo!r}: vertical {spec.vertical!r}, esperado {schema.vertical!r}"
            )
        url_base = url_base_da_spec(spec)
        host = (urlsplit(url_base).hostname or "").lower()
        if not host:
            raise VerticalError(f"spec {arquivo!r}: base_url {url_base!r} sem host")
        fontes.append(
            FonteCatalogo(
                slug=spec.source,
                nome=spec.name or spec.source,
                dominio_host=host,
                url_base=url_base,
                spec_arquivo=arquivo,
                spec_hash=hash_arquivo(caminho),
                robots_policy=spec.robots_policy,
                spec_verificada_em=(
                    spec.last_verified.isoformat() if spec.last_verified is not None else None
                ),
            )
        )
    return sincronizar_catalogo(
        conn,
        VerticalCatalogo(
            slug=schema.vertical,
            nome=registro.nome or schema.vertical,
            schema_versao=schema.versao,
            schema_hash=hash_arquivo(registro.vertical_yaml),
        ),
        fontes,
        _tipos_imovel(schema),
        agora=agora,
    )
