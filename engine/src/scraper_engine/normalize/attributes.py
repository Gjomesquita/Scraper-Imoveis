"""Mapeamento de uma lista ``[{nome, valor}]`` para campos, conforme a spec."""

from __future__ import annotations

import unicodedata
from collections.abc import Callable
from typing import Any

from scraper_engine.errors import NormalizationError
from scraper_engine.normalize.registry import apply_chain
from scraper_engine.paths import get_path
from scraper_engine.spec.models import AttributesSpec


def fold(texto: str) -> str:
    """Minúsculas e sem acentos, para comparação insensível."""
    base = unicodedata.normalize("NFKD", texto)
    return "".join(c for c in base if not unicodedata.combining(c)).casefold()


def match_enum(valor: Any, enum: dict[str, list[str]], padrao: str | None) -> str | None:
    """Primeira chave (na ordem do mapa) com algum trecho contido no texto; senão ``padrao``."""
    if valor is None:
        return None
    texto = fold(str(valor))
    for chave, trechos in enum.items():
        if any(fold(t) in texto for t in trechos):
            return chave
    return padrao


def map_attributes(
    bruto: Any,
    spec: AttributesSpec,
    on_error: Callable[[str], None] | None = None,
    on_enum_default: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Aplica a spec de atributos ao item bruto.

    Atributo ausente não ganha a chave. Erros de normalização chamam ``on_error(campo)``
    e deixam o campo ``None``; uso do ``enum_default`` chama ``on_enum_default(campo)``.
    """
    saida: dict[str, Any] = {}
    lista = get_path(bruto, spec.from_)
    if not isinstance(lista, list):
        return saida
    for par in lista:
        if not isinstance(par, dict):
            continue
        regra = spec.map.get(str(par.get(spec.name_key)))
        if regra is None:
            continue
        try:
            valor = apply_chain(par.get(spec.value_key), regra.parse)
        except (NormalizationError, ValueError, TypeError):
            if on_error:
                on_error(regra.field)
            valor = None
        if regra.enum:
            classe = match_enum(valor, regra.enum, regra.enum_default)
            saida[regra.field] = classe
            if regra.raw_field:
                saida[regra.raw_field] = valor
            if valor is not None and classe == regra.enum_default and on_enum_default:
                on_enum_default(regra.field)
        else:
            saida[regra.field] = valor
    return saida
