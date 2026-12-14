"""Chaves VAPID (D124 item 7).

Formato das chaves: base64url sem preenchimento, como o navegador espera em
``PushManager.subscribe({applicationServerKey})``:

- **privada**: os 32 bytes do escalar da curva P-256 (é o que vai em
  ``IMOVEIS_VAPID_PRIVATE_KEY``; o ``py-vapid`` também aceita a chave em DER, base64url);
- **pública**: o ponto não comprimido (65 bytes, começa com ``0x04``), derivado da privada e
  servido pela API em ``GET /push/chave``.

Sem chave privada o push fica desligado e o resto funciona; chave privada inválida, ou com
assunto vazio ou fora de ``mailto:``/``https://``, é erro de configuração.
"""

from __future__ import annotations

from typing import Any

from py_vapid import Vapid  # type: ignore[import-untyped]
from py_vapid.utils import b64urlencode  # type: ignore[import-untyped]

from scraper_platform.config import Config, ConfigError

_TAMANHO_COORDENADA = 32


def _publica_de(vapid: Any) -> str:
    numeros = vapid.public_key.public_numbers()
    ponto = (
        b"\x04"
        + int(numeros.x).to_bytes(_TAMANHO_COORDENADA, "big")
        + int(numeros.y).to_bytes(_TAMANHO_COORDENADA, "big")
    )
    return str(b64urlencode(ponto))


def gerar_par_vapid() -> tuple[str, str]:
    """Gera um par novo: ``(privada, publica)``, ambas em base64url."""
    vapid = Vapid()
    vapid.generate_keys()
    escalar = int(vapid.private_key.private_numbers().private_value)
    privada = str(b64urlencode(escalar.to_bytes(_TAMANHO_COORDENADA, "big")))
    return privada, _publica_de(vapid)


def carregar_vapid(privada: str) -> Any:
    """A chave privada como objeto do ``py-vapid``; ``ValueError`` se não for uma chave."""
    try:
        return Vapid.from_string(private_key=privada.strip())
    except Exception as exc:  # o py-vapid levanta vários tipos (binascii, ValueError...)
        raise ValueError(f"chave VAPID privada inválida ({type(exc).__name__})") from None


def chave_publica_vapid(privada: str) -> str:
    """Deriva a chave pública (base64url) da privada; ``ValueError`` se inválida."""
    return _publica_de(carregar_vapid(privada))


def assunto_valido(assunto: str) -> bool:
    """O ``sub`` do VAPID: um ``mailto:`` ou um endereço ``https://``."""
    a = assunto.strip()
    return (a.startswith("mailto:") and "@" in a) or (a.startswith("https://") and len(a) > 8)


def confere_vapid(config: Config) -> str | None:
    """Confere a configuração do push e devolve a chave pública, ou ``None`` sem chave privada.

    Levanta ``ConfigError`` se a chave privada é inválida ou se o assunto falta ou é inválido.
    """
    if not config.vapid_private_key:
        return None
    try:
        publica = chave_publica_vapid(config.vapid_private_key)
    except ValueError as exc:
        raise ConfigError(
            f"IMOVEIS_VAPID_PRIVATE_KEY: {exc}; gere uma com `scraper-platform gerar-vapid`"
        ) from None
    if not assunto_valido(config.vapid_subject):
        raise ConfigError(
            f"IMOVEIS_VAPID_SUBJECT={config.vapid_subject!r}: use mailto:voce@exemplo.com ou "
            "um endereço https://"
        )
    return publica
