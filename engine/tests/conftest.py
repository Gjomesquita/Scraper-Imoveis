"""Rede de segurança dos testes do engine: nenhum teste em processo abre sessão HTTP real."""

import pytest


@pytest.fixture(autouse=True)
def _sem_rede(monkeypatch: pytest.MonkeyPatch) -> None:
    def recusa(*_: object, **__: object) -> None:
        raise AssertionError("teste tentou criar uma sessão HTTP real (curl_cffi)")

    monkeypatch.setattr("scraper_engine.fetch.curl._SessaoCurl.__init__", recusa)
