"""Motor de scraping genérico dirigido por specs (não conhece plataforma nem verticais)."""

from scraper_engine.errors import EngineError, ExtractionError, NormalizationError, SpecError
from scraper_engine.fetch import FakeFetcher, Fetcher, FetchResult
from scraper_engine.pipeline import Pipeline
from scraper_engine.postprocess import ContextoPos, Descartar, PosProcessador
from scraper_engine.result import PageResult, RunResult
from scraper_engine.spec import (
    SourceSpec,
    VerticalSpec,
    load_spec,
    load_vertical,
    parse_vertical,
)

__version__ = "0.1.0"

__all__ = [
    "ContextoPos",
    "Descartar",
    "EngineError",
    "ExtractionError",
    "FakeFetcher",
    "FetchResult",
    "Fetcher",
    "NormalizationError",
    "PageResult",
    "Pipeline",
    "PosProcessador",
    "RunResult",
    "SourceSpec",
    "SpecError",
    "VerticalSpec",
    "__version__",
    "load_spec",
    "load_vertical",
    "parse_vertical",
]
