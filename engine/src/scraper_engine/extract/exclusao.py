"""Regras de exclusão declaradas na spec (``extract.exclude``, D87), avaliadas no item bruto."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from scraper_engine.paths import get_path
from scraper_engine.spec.models import CondicaoSpec, ExcludeSpec


def ausente(valor: Any) -> bool:
    """Nulo, texto, lista ou objeto vazio (mesmo critério do ``require``)."""
    return valor is None or (isinstance(valor, str | list | dict) and len(valor) == 0)


def _igual(valor: Any, esperado: Any) -> bool:
    # ``True == 1`` em Python: booleano só é igual a booleano.
    if isinstance(valor, bool) != isinstance(esperado, bool):
        return False
    return bool(valor == esperado)


def _valores(bruto: dict[str, Any], cond: CondicaoSpec) -> list[Any]:
    """Valores examinados: o do ``path`` ou os do par nome/valor (um por elemento)."""
    if not cond.em_par:
        return [get_path(bruto, cond.path or "")]
    lista = get_path(bruto, cond.from_ or "")
    if not isinstance(lista, list):
        return []
    return [
        el.get(cond.value_key or "")
        for el in lista
        if isinstance(el, dict) and el.get(cond.name_key or "") == cond.name
    ]


def casa(bruto: dict[str, Any], cond: CondicaoSpec) -> bool:
    """Se o item bruto satisfaz a condição."""
    operador, operando = cond.operador()
    valores = _valores(bruto, cond)
    if operador == "exists":
        presente = any(not ausente(v) for v in valores)
        return presente is bool(operando)
    if operador == "equals":
        return any(_igual(v, operando) for v in valores)
    return any(_igual(v, o) for v in valores for o in operando)


def motivo_de_exclusao(bruto: dict[str, Any], regras: Sequence[ExcludeSpec]) -> str | None:
    """``motivo`` da primeira regra que casa com o item; ``None`` se nenhuma casa."""
    for regra in regras:
        if casa(bruto, regra.quando):
            return regra.motivo
    return None
