"""Teste mínimo do pacote `scraper_engine`: importa e confere a versão."""

import scraper_engine


def test_engine_importa_e_expoe_versao() -> None:
    assert isinstance(scraper_engine.__version__, str)
    assert scraper_engine.__version__ == "0.1.0"
