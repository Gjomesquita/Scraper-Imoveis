"""Busca de páginas: contrato (``Fetcher``), fetcher falso para testes e o de arquivos locais."""

from scraper_engine.fetch.arquivo import ArquivoFetcher, caminho_de_url
from scraper_engine.fetch.base import FakeFetcher, Fetcher, FetchResult, Sleep

__all__ = ["ArquivoFetcher", "FakeFetcher", "FetchResult", "Fetcher", "Sleep", "caminho_de_url"]
