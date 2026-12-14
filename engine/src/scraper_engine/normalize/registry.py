"""Registro de normalizadores nomeados."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

Normalizer = Callable[[Any], Any]

NORMALIZERS: dict[str, Normalizer] = {}


def register(nome: str) -> Callable[[Normalizer], Normalizer]:
    """Decorador que registra um normalizador sob ``nome``."""

    def _registra(fn: Normalizer) -> Normalizer:
        NORMALIZERS[nome] = fn
        return fn

    return _registra


def get_normalizer(nome: str) -> Normalizer:
    """Normalizador registrado; ``KeyError`` com mensagem clara se não existir."""
    try:
        return NORMALIZERS[nome]
    except KeyError:
        raise KeyError(
            f"normalizador desconhecido: '{nome}' (registrados: {', '.join(sorted(NORMALIZERS))})"
        ) from None


def apply_chain(valor: Any, cadeia: list[str]) -> Any:
    """Aplica a cadeia em ordem; ``None`` interrompe a cadeia (devolve ``None``).

    Levanta ``NormalizationError`` se algum passo não conseguir interpretar o valor.
    """
    for nome in cadeia:
        if valor is None:
            return None
        valor = get_normalizer(nome)(valor)
    return valor
