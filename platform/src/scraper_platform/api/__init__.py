"""API HTTP da plataforma (S8): ``create_app(config)`` e os recursos injetáveis (D111, D112)."""

from scraper_platform.api.app import CAMINHOS_ABERTOS, ExigeToken, SoDestaMaquina, create_app
from scraper_platform.api.recursos import Recursos

__all__ = ["CAMINHOS_ABERTOS", "ExigeToken", "Recursos", "SoDestaMaquina", "create_app"]
