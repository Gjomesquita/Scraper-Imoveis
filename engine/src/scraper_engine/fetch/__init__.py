"""Busca de páginas: contrato (``Fetcher``), fetchers (falso, de arquivos e ``curl_cffi``) e
a fachada ``Guard`` com classificação, retry, espaçamento, disjuntor, orçamento e robots."""

from scraper_engine.fetch.arquivo import ArquivoFetcher, caminho_de_url
from scraper_engine.fetch.base import ErroDeRede, FakeFetcher, Fetcher, FetchResult, Sleep
from scraper_engine.fetch.classificacao import Classificacao, Kind, classifica, parse_retry_after
from scraper_engine.fetch.curl import CurlCffiFetcher
from scraper_engine.fetch.guard import (
    Busca,
    DisjuntorAberto,
    DominioEmPausa,
    Guard,
    OrcamentoEsgotado,
    RobotsIndisponivel,
    RobotsProibe,
)
from scraper_engine.fetch.relogio import Relogio, RelogioSistema
from scraper_engine.fetch.saude import (
    EstadoDisjuntor,
    EstadoDoDisjuntor,
    EstadoPacer,
    HealthStore,
    MemoriaHealthStore,
    RobotsEmCache,
)

__all__ = [
    "ArquivoFetcher",
    "Busca",
    "Classificacao",
    "CurlCffiFetcher",
    "DisjuntorAberto",
    "DominioEmPausa",
    "ErroDeRede",
    "EstadoDisjuntor",
    "EstadoDoDisjuntor",
    "EstadoPacer",
    "FakeFetcher",
    "FetchResult",
    "Fetcher",
    "Guard",
    "HealthStore",
    "Kind",
    "MemoriaHealthStore",
    "OrcamentoEsgotado",
    "Relogio",
    "RelogioSistema",
    "RobotsEmCache",
    "RobotsIndisponivel",
    "RobotsProibe",
    "Sleep",
    "caminho_de_url",
    "classifica",
    "parse_retry_after",
]
