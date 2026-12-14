"""Normalizadores embutidos. Todos devolvem ``None`` para ausente/vazio e levantam
``NormalizationError`` para valor presente que não pode ser interpretado."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

from scraper_engine.errors import NormalizationError
from scraper_engine.normalize.registry import register


def _vazio(v: Any) -> bool:
    return v is None or (isinstance(v, str) and not v.strip())


def _cents(d: Decimal) -> int:
    return int((d * 100).to_integral_value(ROUND_HALF_UP))


@register("str")
def to_str(v: Any) -> str | None:
    """Texto; ``None`` permanece ``None``."""
    return None if v is None else str(v)


@register("money_br")
def money_br(v: Any) -> int | None:
    """Dinheiro em formato brasileiro -> CENTAVOS inteiros.

    "R$ 4.886" -> 488600; "R$ 9.000,01" -> 900001; "R$ 0" -> 0. Com vírgula, o ponto é
    separador de milhar; sem vírgula, todo ponto é milhar.
    """
    if _vazio(v):
        return None
    if isinstance(v, bool):
        raise NormalizationError(f"valor monetário inválido: {v!r}")
    if isinstance(v, int):
        return v * 100
    if isinstance(v, float):
        return _cents(Decimal(str(v)))
    s = re.sub(r"[^\d,.]", "", str(v))
    if not re.search(r"\d", s):
        raise NormalizationError(f"valor monetário sem dígitos: {v!r}")
    s = s.replace(".", "").replace(",", ".") if "," in s else s.replace(".", "")
    try:
        return _cents(Decimal(s))
    except InvalidOperation:
        raise NormalizationError(f"valor monetário inválido: {v!r}") from None


@register("area_m2")
def area_m2(v: Any) -> float | None:
    """Primeiro número do texto como ``float`` (como na PoC-2); vírgula decimal aceita."""
    if _vazio(v):
        return None
    if isinstance(v, int | float) and not isinstance(v, bool):
        return float(v)
    m = re.search(r"\d+(?:[.,]\d+)?", str(v))
    if not m:
        raise NormalizationError(f"área sem número: {v!r}")
    return float(m.group().replace(",", "."))


@register("int_first")
def int_first(v: Any) -> int | None:
    """Primeiro inteiro do texto."""
    if _vazio(v):
        return None
    if isinstance(v, bool):
        raise NormalizationError(f"inteiro inválido: {v!r}")
    m = re.search(r"\d+", str(v))
    if not m:
        raise NormalizationError(f"texto sem inteiro: {v!r}")
    return int(m.group())


@register("epoch_to_iso")
def epoch_to_iso(v: Any) -> str | None:
    """Epoch em segundos -> ``AAAA-MM-DDTHH:MM:SSZ`` (UTC)."""
    if _vazio(v):
        return None
    if isinstance(v, bool):
        raise NormalizationError(f"epoch inválido: {v!r}")
    try:
        return datetime.fromtimestamp(int(v), tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    except (TypeError, ValueError, OverflowError, OSError):
        raise NormalizationError(f"epoch inválido: {v!r}") from None
