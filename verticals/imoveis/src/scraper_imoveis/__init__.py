"""Vertical de imóveis: specs e pós-processamento; depende só do motor."""

from scraper_engine import VerticalRegistrada

from scraper_imoveis.postprocess import POSPROCESSADORES, caminho_vertical

__version__ = "0.1.0"

# Registro lido pelo CLI do engine pelo entry point `scraper_engine.verticais` (D55).
VERTICAL = VerticalRegistrada(vertical_yaml=caminho_vertical(), posprocessadores=POSPROCESSADORES)

__all__ = ["VERTICAL", "__version__"]
