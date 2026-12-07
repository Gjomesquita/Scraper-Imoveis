"""Modelos Pydantic da spec de uma fonte e a carga do YAML.

Chaves desconhecidas são rejeitadas, exceto as que começam com ``x-`` (extensões
reservadas a camadas superiores), que são aceitas e ignoradas.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from scraper_engine.errors import SpecError


class _SpecModel(BaseModel):
    """Base: proíbe chaves extras, mas descarta as extensões ``x-*``."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    @model_validator(mode="before")
    @classmethod
    def _descarta_extensoes(cls, data: Any) -> Any:
        if isinstance(data, dict):
            return {
                k: v for k, v in data.items() if not (isinstance(k, str) and k.startswith("x-"))
            }
        return data


class FieldSpec(_SpecModel):
    """Um campo do item: caminho no item bruto e cadeia de normalizadores."""

    path: str
    parse: list[str] = Field(default_factory=list)


class AttrMap(_SpecModel):
    """Como um atributo nomeado vira um campo do item."""

    field: str
    parse: list[str] = Field(default_factory=list)
    raw_field: str | None = None
    # valor do enum -> trechos que o texto da fonte pode conter (primeiro que casar vence).
    enum: dict[str, list[str]] | None = None
    enum_default: str | None = None


class AttributesSpec(_SpecModel):
    """Lista de pares nome/valor do item bruto mapeada para campos."""

    from_: str = Field(alias="from")
    name_key: str
    value_key: str
    map: dict[str, AttrMap]


class ExtractSpec(_SpecModel):
    """Como extrair os itens brutos de uma página."""

    type: Literal["rsc_json"]
    items_key: str
    require: list[str] = Field(default_factory=list)
    total_key: str | None = None
    page_size_key: str | None = None


class SourceSpec(_SpecModel):
    """Spec completa de uma fonte."""

    source: str
    name: str | None = None
    base_url: str | None = None
    vertical: str
    robots_policy: Literal["strict", "ignore"] = "strict"
    last_verified: date | None = None
    extract: ExtractSpec
    fields: dict[str, FieldSpec]
    attributes: AttributesSpec | None = None


def formata_erros_validacao(exc: ValidationError) -> str:
    """Lista os erros do Pydantic, um por linha, com o caminho da chave."""
    return "\n".join(
        f"  - {'.'.join(str(p) for p in e['loc']) or '<raiz>'}: {e['msg']}"
        for e in exc.errors(include_url=False)
    )


def le_yaml(path: str | Path, rotulo: str = "spec") -> tuple[Any, str]:
    """Lê ``path`` com ``yaml.safe_load``; devolve (dados, origem). Erros viram ``SpecError``."""
    caminho = Path(path)
    try:
        data = yaml.safe_load(caminho.read_text(encoding="utf-8"))
    except OSError as exc:
        raise SpecError(f"{caminho}: não foi possível ler a {rotulo} ({exc})") from exc
    except yaml.YAMLError as exc:
        raise SpecError(f"{caminho}: YAML malformado ({exc})") from exc
    return data, str(caminho)


def parse_spec(data: Any, origem: str = "<memória>") -> SourceSpec:
    """Valida um dicionário (já lido do YAML) como ``SourceSpec``."""
    if not isinstance(data, dict):
        raise SpecError(f"{origem}: a spec deve ser um mapeamento YAML na raiz")
    try:
        return SourceSpec.model_validate(data)
    except ValidationError as exc:
        raise SpecError(f"{origem}: spec inválida\n" + formata_erros_validacao(exc)) from exc


def load_spec(path: str | Path) -> SourceSpec:
    """Lê e valida o YAML de ``path`` (``yaml.safe_load``); erro claro se inválido."""
    data, origem = le_yaml(path, "spec")
    return parse_spec(data, origem)
