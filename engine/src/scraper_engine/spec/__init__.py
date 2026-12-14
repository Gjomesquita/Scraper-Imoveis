"""Modelos da spec de fonte e carga do YAML."""

from scraper_engine.spec.models import (
    AttributesSpec,
    AttrMap,
    ExtractSpec,
    FieldSpec,
    SourceSpec,
    load_spec,
    parse_spec,
)

__all__ = [
    "AttrMap",
    "AttributesSpec",
    "ExtractSpec",
    "FieldSpec",
    "SourceSpec",
    "load_spec",
    "parse_spec",
]
