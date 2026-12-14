"""Vertical de imóveis: specs e pós-processamento; depende só do motor."""

from pathlib import Path

from scraper_engine import VerticalRegistrada

from scraper_imoveis.params import ParamsImoveis, params_da_busca
from scraper_imoveis.postprocess import POSPROCESSADORES, caminho_vertical

__version__ = "0.1.0"

# Registro lido pelo CLI do engine pelo entry point `scraper_engine.verticais` (D55); o modelo
# de parâmetros valida `--params` antes de montar as buscas (D77, D78), e `params_da_busca`
# deriva deles a lista de cidades (UF e trecho da URL) que vai para a URL (D121 itens 1 e 2).
VERTICAL = VerticalRegistrada(
    vertical_yaml=caminho_vertical(),
    posprocessadores=POSPROCESSADORES,
    modelo_params=ParamsImoveis,
    params_da_busca=params_da_busca,
    nome="Imóveis",
    pasta_specs=Path(__file__).with_name("sources"),
    fontes=("olx-imoveis.yaml",),
)

__all__ = ["VERTICAL", "ParamsImoveis", "__version__"]
