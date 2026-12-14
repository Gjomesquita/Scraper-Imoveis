"""Comando ``scraper-platform``: ``migrar``, ``sincronizar``, ``agendador`` (D108 item 8),
``servir`` e ``gerar-token`` (D112 item 11) e ``gerar-vapid`` (D124 item 7).

O banco vem de ``IMOVEIS_DB_PATH`` (ou ``--db``); o agendador só sobe com
``IMOVEIS_SCHEDULER_ENABLED`` ligado (D107 item 1), sozinho (``agendador``) ou dentro da API
(``servir``, D111 item 1). ``servir`` sobe o Uvicorn com um worker em ``IMOVEIS_HOST`` e
``IMOVEIS_PORT``, e recusa banco não migrado e configuração de autenticação inválida (no modo
``token``, token ausente ou curto; no ``desligada``, ``IMOVEIS_HOST`` fora desta máquina, D122);
não sincroniza o catálogo. ``servir`` e ``agendador`` recusam chave VAPID inválida ou sem
assunto; sem chave, sobem com o push desligado (D124 item 7). Com ``IMOVEIS_WEB_DIR``, ``servir``
serve também o front compilado e recusa a pasta sem ``index.html`` (D125 item 1).

``gerar-vapid`` imprime um par novo de chaves VAPID: a linha da privada, pronta para o ambiente,
e a pública num comentário (a API a serve em ``GET /push/chave``; não é preciso copiá-la).

Códigos de saída: 0 sucesso (ou agendador desligado pela configuração), 1 erro, 2 uso inválido
(``argparse``).
"""

from __future__ import annotations

import argparse
import asyncio
import dataclasses
import logging
import secrets
import sys
from collections.abc import Sequence
from importlib.metadata import entry_points
from pathlib import Path
from typing import TextIO

import uvicorn
from scraper_engine import GRUPO_VERTICAIS

from scraper_platform.agendador import confere_banco_migrado, rodar_agendador
from scraper_platform.api import create_app
from scraper_platform.catalogo_motor import sincronizar_catalogo_da_vertical
from scraper_platform.config import Config, ConfigError, confere_autenticacao, confere_web
from scraper_platform.db import abrir, migrar
from scraper_platform.notificacoes import confere_vapid, gerar_par_vapid
from scraper_platform.tempo import agora_utc

log = logging.getLogger("scraper_platform.cli")


def _diz(mensagem: str, *, file: TextIO | None = None) -> None:
    """Mensagem de uma linha para a pessoa (stdout, ou stderr para erros)."""
    (file or sys.stdout).write(mensagem + "\n")


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="scraper-platform", description="Plataforma do Scraper Searcher."
    )
    p.add_argument("--db", type=Path, help="arquivo do banco (padrão: IMOVEIS_DB_PATH)")
    sub = p.add_subparsers(dest="comando", required=True)
    sub.add_parser("migrar", help="aplica as migrações pendentes (cria o banco se faltar)")
    s = sub.add_parser("sincronizar", help="sincroniza o catálogo a partir das specs")
    s.add_argument("verticais", nargs="*", help="nomes das verticais (padrão: todas as instaladas)")
    sub.add_parser("agendador", help="sobe o processo agendador (um por banco)")
    sub.add_parser("servir", help="sobe a API (e o agendador, se ligado) com um worker")
    sub.add_parser("gerar-token", help="imprime um token novo para IMOVEIS_API_TOKEN")
    sub.add_parser("gerar-vapid", help="imprime um par novo de chaves VAPID (Web Push)")
    return p


def verticais_instaladas() -> list[str]:
    """Nomes dos entry points de vertical instalados (D55)."""
    return sorted({ep.name for ep in entry_points(group=GRUPO_VERTICAIS)})


def _migrar(db: Path) -> int:
    db.parent.mkdir(parents=True, exist_ok=True)
    conn = abrir(db)
    try:
        novas = migrar(conn, agora=agora_utc())
    finally:
        conn.close()
    if novas:
        _diz(f"migrações aplicadas: {', '.join(f'{v:04d}' for v in novas)}")
    else:
        _diz("banco já está em dia")
    return 0


def _sincronizar(db: Path, nomes: Sequence[str]) -> int:
    if not db.exists():
        _diz(f"banco {db} não existe: rode `scraper-platform migrar`", file=sys.stderr)
        return 1
    alvo = list(nomes) or verticais_instaladas()
    if not alvo:
        _diz("nenhuma vertical instalada", file=sys.stderr)
        return 1
    conn = abrir(db)
    try:
        confere_banco_migrado(conn)
        for nome in alvo:
            r = sincronizar_catalogo_da_vertical(conn, nome, agora=agora_utc())
            _diz(
                f"{nome}: {len(r.fonte_ids)} fonte(s); alteradas: "
                f"{', '.join(r.fontes_alteradas) or 'nenhuma'}"
                f"{'; schema alterado' if r.vertical_alterada else ''}"
            )
    finally:
        conn.close()
    return 0


def _agendador(config: Config) -> int:
    if not config.scheduler_enabled:
        _diz("agendador desligado (IMOVEIS_SCHEDULER_ENABLED=false)", file=sys.stderr)
        return 0
    try:
        confere_vapid(config)  # D124 item 7
    except ConfigError as exc:
        _diz(f"configuração inválida: {exc}", file=sys.stderr)
        return 1
    if not config.db_path.exists():
        _diz(f"banco {config.db_path} não existe: rode `scraper-platform migrar`", file=sys.stderr)
        return 1
    try:
        asyncio.run(rodar_agendador(config))
    except KeyboardInterrupt:
        log.info("agendador encerrado")
    return 0


def _servir(config: Config) -> int:
    try:
        confere_autenticacao(config)  # D112 item 2, D122 itens 2 e 5
        confere_vapid(config)  # D124 item 7
        confere_web(config)  # D125 item 1
    except ConfigError as exc:
        _diz(f"configuração inválida: {exc}", file=sys.stderr)
        return 1
    if not config.db_path.exists():
        _diz(f"banco {config.db_path} não existe: rode `scraper-platform migrar`", file=sys.stderr)
        return 1
    conn = abrir(config.db_path)
    try:
        confere_banco_migrado(conn)  # D112 item 11: recusa antes de abrir a porta
    finally:
        conn.close()
    app = create_app(config)
    # Um worker e sem reload: um só processo com o agendador por banco (D107, D111 item 1).
    uvicorn.run(app, host=config.host, port=config.port, workers=1, log_level="info")
    return 0


def _gerar_token() -> int:
    _diz(secrets.token_urlsafe(32))  # D112 item 11
    return 0


def _gerar_vapid() -> int:
    privada, publica = gerar_par_vapid()  # D124 item 7
    _diz(f"IMOVEIS_VAPID_PRIVATE_KEY={privada}")
    _diz(f"# chave pública (a API a serve em GET /push/chave): {publica}")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    try:
        config = Config.do_ambiente()
    except ConfigError as exc:
        _diz(f"configuração inválida: {exc}", file=sys.stderr)
        return 1
    if args.db is not None:
        config = dataclasses.replace(config, db_path=args.db)
    try:
        if args.comando == "migrar":
            return _migrar(config.db_path)
        if args.comando == "sincronizar":
            return _sincronizar(config.db_path, args.verticais)
        if args.comando == "servir":
            return _servir(config)
        if args.comando == "gerar-token":
            return _gerar_token()
        if args.comando == "gerar-vapid":
            return _gerar_vapid()
        return _agendador(config)
    except Exception as exc:  # erro de uso do banco/catálogo: mensagem curta, código 1
        _diz(f"erro: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
