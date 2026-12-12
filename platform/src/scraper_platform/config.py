"""Configuração da plataforma por variáveis ``IMOVEIS_*`` (D108 item 7), sem Pydantic (D104).

Variáveis usadas: ``IMOVEIS_DB_PATH``, ``IMOVEIS_SCHEDULER_ENABLED`` e, desde a S8 (D11, D112),
``IMOVEIS_API_TOKEN``, ``IMOVEIS_CORS_ORIGINS``, ``IMOVEIS_HOST`` e ``IMOVEIS_PORT``.
``IMOVEIS_TZ`` não é usada (D108 item 1). As do Web Push e do motor (``IMOVEIS_FETCH_PROFILE``,
``IMOVEIS_SPEC_DIRS``...) ficam para quando houver uso. O arquivo ``.env`` não é lido aqui: as
variáveis vêm do ambiente do processo (D110 item 5, D112 item 1).
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

#: Padrões do ``.env.example``.
DB_PATH_PADRAO = "./data/imoveis.db"
HOST_PADRAO = "127.0.0.1"
PORTA_PADRAO = 8000
#: Tamanho mínimo do token da API (D112 item 2).
TOKEN_MINIMO = 32

_VERDADEIRO = frozenset({"1", "true", "t", "yes", "y", "on", "sim", "s"})
_FALSO = frozenset({"0", "false", "f", "no", "n", "off", "nao", "não"})


class ConfigError(ValueError):
    """Variável de ambiente com valor inválido."""


def _booleano(nome: str, valor: str | None, padrao: bool) -> bool:
    if valor is None or not valor.strip():
        return padrao
    v = valor.strip().lower()
    if v in _VERDADEIRO:
        return True
    if v in _FALSO:
        return False
    raise ConfigError(f"{nome}={valor!r}: use true ou false")


def _porta(valor: str | None) -> int:
    if valor is None or not valor.strip():
        return PORTA_PADRAO
    try:
        porta = int(valor.strip())
    except ValueError:
        raise ConfigError(f"IMOVEIS_PORT={valor!r}: use um número de porta") from None
    if not 1 <= porta <= 65535:
        raise ConfigError(f"IMOVEIS_PORT={valor!r}: fora de 1 a 65535")
    return porta


def _lista(valor: str | None) -> tuple[str, ...]:
    """Lista separada por vírgula, sem itens vazios."""
    return tuple(p.strip() for p in (valor or "").split(",") if p.strip())


def confere_token(token: str) -> None:
    """Token obrigatório, com pelo menos ``TOKEN_MINIMO`` caracteres (D112 item 2)."""
    if not token:
        raise ConfigError("IMOVEIS_API_TOKEN vazio: gere um com `scraper-platform gerar-token`")
    if len(token) < TOKEN_MINIMO:
        raise ConfigError(
            f"IMOVEIS_API_TOKEN tem {len(token)} caracteres; o mínimo é {TOKEN_MINIMO}"
        )


@dataclass(frozen=True)
class Config:
    db_path: Path
    #: Liga o agendador neste processo (um só processo agendador por banco, D107 item 1).
    scheduler_enabled: bool = True
    #: Token da API (D112 item 2); fora do ``repr`` para não sair em log.
    api_token: str = field(default="", repr=False)
    #: Origens aceitas pelo CORS (D112 item 4); vazio = nenhuma.
    cors_origins: tuple[str, ...] = ()
    host: str = HOST_PADRAO
    port: int = PORTA_PADRAO

    @classmethod
    def do_ambiente(cls, ambiente: Mapping[str, str] | None = None) -> Config:
        """Lê as variáveis de ``ambiente`` (padrão: ``os.environ``)."""
        env = os.environ if ambiente is None else ambiente
        caminho = (env.get("IMOVEIS_DB_PATH") or "").strip() or DB_PATH_PADRAO
        return cls(
            db_path=Path(caminho),
            scheduler_enabled=_booleano(
                "IMOVEIS_SCHEDULER_ENABLED", env.get("IMOVEIS_SCHEDULER_ENABLED"), True
            ),
            api_token=(env.get("IMOVEIS_API_TOKEN") or "").strip(),
            cors_origins=_lista(env.get("IMOVEIS_CORS_ORIGINS")),
            host=(env.get("IMOVEIS_HOST") or "").strip() or HOST_PADRAO,
            port=_porta(env.get("IMOVEIS_PORT")),
        )
