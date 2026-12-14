"""Registro de normalizadores nomeados e os embutidos."""

from scraper_engine.normalize import builtin as _builtin  # noqa: F401  (registra os embutidos)
from scraper_engine.normalize.attributes import map_attributes
from scraper_engine.normalize.registry import NORMALIZERS, apply_chain, get_normalizer, register

__all__ = ["NORMALIZERS", "apply_chain", "get_normalizer", "map_attributes", "register"]
