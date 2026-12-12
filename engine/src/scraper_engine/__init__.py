"""Motor de scraping genérico dirigido por specs (não conhece plataforma nem verticais)."""

from scraper_engine.busca import BuscaMontada, monta_buscas, requisicoes_previstas
from scraper_engine.errors import (
    EngineError,
    ExtractionError,
    NormalizationError,
    ParamsError,
    SpecError,
    VerticalError,
)
from scraper_engine.execucao import executar_fonte, prepara_buscas
from scraper_engine.fetch import (
    ArquivoFetcher,
    CurlCffiFetcher,
    EstadoDisjuntor,
    EstadoDoDisjuntor,
    EstadoPacer,
    FakeFetcher,
    Fetcher,
    FetchResult,
    Guard,
    HealthStore,
    Kind,
    MemoriaHealthStore,
    Relogio,
    RobotsEmCache,
)
from scraper_engine.pipeline import Pipeline
from scraper_engine.postprocess import ContextoPos, Descartar, PosProcessador
from scraper_engine.result import (
    ESTADO_SAUDE,
    BuscaResult,
    Outcome,
    PageResult,
    Requisicao,
    RunResult,
    StopReason,
)
from scraper_engine.spec import (
    SourceSpec,
    VerticalSpec,
    load_spec,
    load_vertical,
    parse_vertical,
)
from scraper_engine.verticais import GRUPO as GRUPO_VERTICAIS
from scraper_engine.verticais import VerticalRegistrada, descobrir_vertical, valida_params

__version__ = "0.1.0"

__all__ = [
    "GRUPO_VERTICAIS",
    "BuscaMontada",
    "BuscaResult",
    "ParamsError",
    "executar_fonte",
    "monta_buscas",
    "prepara_buscas",
    "requisicoes_previstas",
    "valida_params",
    "ArquivoFetcher",
    "CurlCffiFetcher",
    "Guard",
    "Kind",
    "MemoriaHealthStore",
    "HealthStore",
    "EstadoDisjuntor",
    "EstadoDoDisjuntor",
    "EstadoPacer",
    "RobotsEmCache",
    "Relogio",
    "ESTADO_SAUDE",
    "Requisicao",
    "StopReason",
    "Outcome",
    "VerticalError",
    "VerticalRegistrada",
    "descobrir_vertical",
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
