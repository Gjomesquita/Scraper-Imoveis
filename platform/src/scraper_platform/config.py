"""Configuração da plataforma por variáveis ``IMOVEIS_*`` (D108 item 7), sem Pydantic (D104).

Só as variáveis que a plataforma usa hoje: ``IMOVEIS_DB_PATH`` e ``IMOVEIS_SCHEDULER_ENABLED``.
``IMOVEIS_TZ`` não é usada (D108 item 1). As do servidor, do Web Push e do motor
(``IMOVEIS_HOST``, ``IMOVEIS_PORT``, ``IMOVEIS_FETCH_PROFILE``, ``IMOVEIS_SPEC_DIRS``...) ficam
para quando houver uso (S8 em diante; D108, consequências). O arquivo ``.env`` não é lido aqui:
as variáveis vêm do ambiente do processo.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

#: Padrão do ``.env.example``.
DB_PATH_PADRAO = "./data/imoveis.db"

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


@dataclass(frozen=True)
class Config:
    db_path: Path
    #: Liga o agendador neste processo (um só processo agendador por banco, D107 item 1).
    scheduler_enabled: bool = True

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
        )
