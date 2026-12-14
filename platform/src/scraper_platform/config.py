"""Configuração da plataforma por variáveis ``IMOVEIS_*`` (D108 item 7), sem Pydantic (D104).

Variáveis usadas: ``IMOVEIS_DB_PATH``, ``IMOVEIS_SCHEDULER_ENABLED`` e, desde a S8 (D11, D112),
``IMOVEIS_API_TOKEN``, ``IMOVEIS_CORS_ORIGINS``, ``IMOVEIS_HOST`` e ``IMOVEIS_PORT``, e desde a
D122, ``IMOVEIS_AUTH``; desde a S10 (D124 item 7), as do Web Push: ``IMOVEIS_VAPID_PRIVATE_KEY`` e
``IMOVEIS_VAPID_SUBJECT``; desde a S11 (D125 item 1), ``IMOVEIS_WEB_DIR``.
``IMOVEIS_TZ`` não é usada (D108 item 1). As do motor (``IMOVEIS_FETCH_PROFILE``,
``IMOVEIS_SPEC_DIRS``...) ficam para quando houver uso. O arquivo ``.env`` não é lido aqui: as
variáveis vêm do ambiente do processo (D110 item 5, D112 item 1).
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

#: Padrões do ``.env.example``.
DB_PATH_PADRAO = "./data/imoveis.db"
HOST_PADRAO = "127.0.0.1"
PORTA_PADRAO = 8000
#: Tamanho mínimo do token da API (D112 item 2).
TOKEN_MINIMO = 32

#: Modo de autenticação da API (D122 item 1): ``token`` (padrão, D112) ou ``desligada``.
Autenticacao = Literal["token", "desligada"]
AUTENTICACAO_PADRAO: Autenticacao = "token"
#: Endereços desta máquina em que o modo ``desligada`` vale (D122 item 2).
HOSTS_LOCAIS = frozenset({"127.0.0.1", "::1", "localhost"})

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


def _autenticacao(valor: str | None) -> Autenticacao:
    if valor is None or not valor.strip():
        return AUTENTICACAO_PADRAO
    v = valor.strip().lower()
    if v == "token":
        return "token"
    if v == "desligada":
        return "desligada"
    raise ConfigError(f"IMOVEIS_AUTH={valor!r}: use token ou desligada")


def _pasta(valor: str | None) -> Path | None:
    v = (valor or "").strip()
    return Path(v) if v else None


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
    #: ``token`` exige ``Authorization: Bearer``; ``desligada`` só aceita esta máquina (D122).
    autenticacao: Autenticacao = AUTENTICACAO_PADRAO
    #: Chave VAPID privada (D124 item 7); vazia = push desligado. Fora do ``repr``.
    vapid_private_key: str = field(default="", repr=False)
    #: Assunto (``sub``) do VAPID: ``mailto:...`` ou ``https://...``.
    vapid_subject: str = ""
    #: Pasta do front compilado, servido pela API na mesma origem (D125 item 1); ``None`` =
    #: a API não serve arquivos.
    web_dir: Path | None = None
    #: A porta foi publicada só em 127.0.0.1 (imagem Docker, D126 item 1): ``desligada`` vale
    #: mesmo com ``host`` 0.0.0.0.
    publicacao_local: bool = False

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
            autenticacao=_autenticacao(env.get("IMOVEIS_AUTH")),
            vapid_private_key=(env.get("IMOVEIS_VAPID_PRIVATE_KEY") or "").strip(),
            vapid_subject=(env.get("IMOVEIS_VAPID_SUBJECT") or "").strip(),
            web_dir=_pasta(env.get("IMOVEIS_WEB_DIR")),
            publicacao_local=_booleano(
                "IMOVEIS_PUBLICACAO_LOCAL", env.get("IMOVEIS_PUBLICACAO_LOCAL"), False
            ),
        )


def confere_autenticacao(config: Config) -> None:
    """Token válido no modo ``token`` (D112 item 2, D122 item 5); no ``desligada``, a API só
    pode escutar nesta máquina (D122 item 2) ou estar publicada só nela (D126 item 1)."""
    if config.autenticacao == "token":
        confere_token(config.api_token)
        return
    if config.publicacao_local:
        return
    if config.host.strip().lower() not in HOSTS_LOCAIS:
        raise ConfigError(
            f"IMOVEIS_AUTH=desligada só vale com IMOVEIS_HOST em 127.0.0.1, ::1 ou localhost "
            f"(está {config.host!r}) ou com IMOVEIS_PUBLICACAO_LOCAL=true; para aceitar pedidos "
            "de fora, use IMOVEIS_AUTH=token"
        )


def confere_web(config: Config) -> None:
    """Com ``IMOVEIS_WEB_DIR``, a pasta tem de existir e ter o ``index.html`` do front (D125
    item 1)."""
    if config.web_dir is None:
        return
    if not (config.web_dir / "index.html").is_file():
        raise ConfigError(
            f"IMOVEIS_WEB_DIR={str(config.web_dir)!r}: pasta sem index.html; aponte para a "
            "saída do `npm run build` (web/dist) ou deixe vazia"
        )
