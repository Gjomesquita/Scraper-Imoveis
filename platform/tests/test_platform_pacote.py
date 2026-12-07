"""Teste mínimo do pacote `scraper_platform`: importa e confere a versão."""

import scraper_platform


def test_platform_importa_e_expoe_versao() -> None:
    assert isinstance(scraper_platform.__version__, str)
    assert scraper_platform.__version__ == "0.1.0"
