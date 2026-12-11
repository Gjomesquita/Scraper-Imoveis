"""Datas do banco: texto ISO-8601 em UTC com ``Z`` e sem fração (D38, convenção C9)."""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta

_FORMATO = "%Y-%m-%dT%H:%M:%SZ"
_PADRAO = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z")


def iso_z(momento: datetime) -> str:
    """Data/hora com fuso -> texto UTC com ``Z``. Datas sem fuso são recusadas."""
    if momento.tzinfo is None:
        raise ValueError("datetime sem fuso: use um datetime ciente de fuso (UTC)")
    return momento.astimezone(UTC).strftime(_FORMATO)


def agora_utc() -> datetime:
    return datetime.now(UTC)


def iso_z_valido(valor: object) -> bool:
    """Verdadeiro se ``valor`` é texto no formato do banco e uma data que existe."""
    if not isinstance(valor, str) or not _PADRAO.fullmatch(valor):
        return False
    try:
        datetime.strptime(valor, _FORMATO)
    except ValueError:
        return False
    return True


def normaliza_iso_z(valor: object) -> str | None:
    """Aceita ISO com ``Z`` ou com deslocamento e devolve o formato do banco; senão ``None``."""
    if iso_z_valido(valor):
        return str(valor)
    if not isinstance(valor, str):
        return None
    try:
        momento = datetime.fromisoformat(valor)
    except ValueError:
        return None
    if momento.tzinfo is None:
        return None
    return iso_z(momento)


def menos_dias(momento: datetime, dias: int) -> str:
    """Texto do instante ``dias`` dias antes de ``momento`` (corte de retenção)."""
    return iso_z(momento - timedelta(days=dias))
