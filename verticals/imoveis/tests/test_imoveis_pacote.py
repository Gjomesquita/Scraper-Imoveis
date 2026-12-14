"""Teste mínimo do pacote `scraper_imoveis`: importa e confere a versão."""

import scraper_imoveis


def test_imoveis_importa_e_expoe_versao() -> None:
    assert isinstance(scraper_imoveis.__version__, str)
    assert scraper_imoveis.__version__ == "0.1.0"
