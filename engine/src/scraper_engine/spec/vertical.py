"""Schema de uma vertical (``vertical.yaml``) e a validação de itens contra ele.

A vertical declara os campos do nível de cima do item (``campos``) e, opcionalmente, os
de ``item["atributos"]`` (``atributos``). O engine não conhece nenhuma vertical: só confere
tipos, nulos e enums. Item fora do schema NÃO é descartado; os erros viram contagens
(ver ``erros_do_item``).

Formato::

    vertical: livros
    versao: 1
    campos:
      titulo: { tipo: str }
      preco: { tipo: centavos, nulo: true }
      genero: { tipo: enum, valores: [ficcao, tecnico], nulo: false }
    atributos:
      paginas: { tipo: int }

Chaves ``x-*`` são aceitas e ignoradas, como na spec de fonte.
"""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import Field, ValidationError, model_validator

from scraper_engine.errors import SpecError
from scraper_engine.spec.models import _SpecModel, formata_erros_validacao, le_yaml

TipoCampo = Literal["str", "int", "centavos", "float", "bool", "data_iso", "enum"]

#: Campos que o engine sempre preenche; não precisam (nem podem) ser declarados.
CAMPOS_IMPLICITOS: frozenset[str] = frozenset({"fonte", "vertical", "atributos", "coletado_em"})

_DATA_ISO = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z")


class CampoVertical(_SpecModel):
    """Declaração de um campo: tipo, se aceita nulo e, para ``enum``, os valores."""

    tipo: TipoCampo
    nulo: bool = True
    valores: list[str] | None = None

    @model_validator(mode="after")
    def _confere_valores(self) -> CampoVertical:
        if self.tipo == "enum" and not self.valores:
            raise ValueError("tipo enum exige 'valores' não vazio")
        if self.tipo != "enum" and self.valores is not None:
            raise ValueError("'valores' só vale para tipo enum")
        return self


class VerticalSpec(_SpecModel):
    """Schema completo de uma vertical."""

    vertical: str
    versao: int
    campos: dict[str, CampoVertical]
    atributos: dict[str, CampoVertical] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _sem_campos_implicitos(self) -> VerticalSpec:
        reservados = sorted(CAMPOS_IMPLICITOS & self.campos.keys())
        if reservados:
            raise ValueError(f"campos implícitos do engine não são declarados: {reservados}")
        return self


def parse_vertical(data: Any, origem: str = "<memória>") -> VerticalSpec:
    """Valida um dicionário (já lido do YAML) como ``VerticalSpec``."""
    if not isinstance(data, dict):
        raise SpecError(f"{origem}: a vertical deve ser um mapeamento YAML na raiz")
    try:
        return VerticalSpec.model_validate(data)
    except ValidationError as exc:
        raise SpecError(f"{origem}: vertical inválida\n" + formata_erros_validacao(exc)) from exc


def load_vertical(path: str | Path) -> VerticalSpec:
    """Lê e valida o ``vertical.yaml`` de ``path``; erro claro (``SpecError``) se inválido."""
    data, origem = le_yaml(path, "vertical")
    return parse_vertical(data, origem)


def _data_iso_valida(valor: str) -> bool:
    if not _DATA_ISO.fullmatch(valor):
        return False
    try:
        datetime.strptime(valor, "%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        return False
    return True


def _tipo_ok(campo: CampoVertical, valor: Any) -> bool:
    """Confere só o tipo (``enum`` é conferido à parte). ``bool`` nunca passa como número."""
    if campo.tipo == "bool":
        return isinstance(valor, bool)
    if isinstance(valor, bool):
        return False
    if campo.tipo == "int":
        return isinstance(valor, int)
    if campo.tipo == "centavos":
        return isinstance(valor, int) and valor >= 0
    if campo.tipo == "float":
        return isinstance(valor, int | float)
    if campo.tipo == "data_iso":
        return isinstance(valor, str) and _data_iso_valida(valor)
    return isinstance(valor, str)  # str e enum


def _erros_do_grupo(
    declarados: dict[str, CampoVertical],
    valores: dict[str, Any],
    prefixo: str,
    ignorar: frozenset[str],
) -> list[str]:
    erros: list[str] = []
    for nome, campo in declarados.items():
        valor = valores.get(nome)
        if valor is None:
            if not campo.nulo:
                erros.append(f"{prefixo}{nome}:nulo")
        elif not _tipo_ok(campo, valor):
            erros.append(f"{prefixo}{nome}:tipo")
        elif campo.tipo == "enum" and valor not in (campo.valores or []):
            erros.append(f"{prefixo}{nome}:valor_fora_do_enum")
    erros += [
        f"{prefixo}{nome}:nao_declarado"
        for nome in valores
        if nome not in declarados and nome not in ignorar
    ]
    return erros


def erros_do_item(vertical: VerticalSpec, item: dict[str, Any]) -> list[str]:
    """Chaves de erro de schema do item, em ordem estável (declarados, depois extras).

    Chaves: ``<campo>:tipo``, ``<campo>:nulo``, ``<campo>:valor_fora_do_enum`` e
    ``<campo>:nao_declarado``; atributos usam o prefixo ``atributos.<nome>``. Campo
    declarado ausente equivale a ``None``. Se ``atributos`` existir e não for um
    dicionário, conta ``atributos:tipo``.
    """
    erros = _erros_do_grupo(vertical.campos, item, "", CAMPOS_IMPLICITOS)
    atributos = item.get("atributos")
    if atributos is None:
        atributos = {}
    if not isinstance(atributos, dict):
        erros.append("atributos:tipo")
        atributos = {}
    erros += _erros_do_grupo(vertical.atributos, atributos, "atributos.", frozenset())
    return erros
