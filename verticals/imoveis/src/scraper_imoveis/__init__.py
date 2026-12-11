"""Vertical de imóveis: specs e pós-processamento; depende só do motor."""

from pathlib import Path

from scraper_engine import VerticalRegistrada

from scraper_imoveis.params import ParamsImoveis
from scraper_imoveis.postprocess import POSPROCESSADORES, caminho_vertical

__version__ = "0.1.0"

# Registro lido pelo CLI do engine pelo entry point `scraper_engine.verticais` (D55); o modelo
# de parâmetros valida `--params` antes de montar as buscas (D77, D78).
VERTICAL = VerticalRegistrada(
    vertical_yaml=caminho_vertical(),
    posprocessadores=POSPROCESSADORES,
    modelo_params=ParamsImoveis,
    nome="Imóveis",
    pasta_specs=Path(__file__).with_name("sources"),
    fontes=("olx-imoveis.yaml",),
)

__all__ = ["VERTICAL", "ParamsImoveis", "__version__"]
