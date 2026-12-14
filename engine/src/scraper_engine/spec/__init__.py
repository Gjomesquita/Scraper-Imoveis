"""Modelos da spec de fonte, do schema da vertical e carga dos YAMLs."""

from scraper_engine.spec.models import (
    AttributesSpec,
    AttrMap,
    CondicaoSpec,
    ExcludeSpec,
    ExtractSpec,
    FieldSpec,
    PaginationSpec,
    QueryParamSpec,
    SearchSpec,
    SourceSpec,
    load_spec,
    parse_spec,
)
from scraper_engine.spec.vertical import (
    CampoVertical,
    VerticalSpec,
    erros_do_item,
    load_vertical,
    parse_vertical,
)

__all__ = [
    "AttrMap",
    "AttributesSpec",
    "CampoVertical",
    "CondicaoSpec",
    "ExcludeSpec",
    "ExtractSpec",
    "FieldSpec",
    "PaginationSpec",
    "QueryParamSpec",
    "SearchSpec",
    "SourceSpec",
    "VerticalSpec",
    "erros_do_item",
    "load_spec",
    "load_vertical",
    "parse_spec",
    "parse_vertical",
]
