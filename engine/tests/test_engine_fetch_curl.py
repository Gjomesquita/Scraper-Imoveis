"""``CurlCffiFetcher`` com sessão injetada: nenhum socket é aberto (D73)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import timedelta

import pytest
from curl_cffi.requests import exceptions as cx
from scraper_engine.fetch.base import ErroDeRede
from scraper_engine.fetch.curl import CurlCffiFetcher, RespostaHttp

URL = "https://site.example/lista"


@dataclass
class Cabecalhos:
    pares: list[tuple[str, str | None]]

    def items(self) -> list[tuple[str, str | None]]:
        return self.pares


@dataclass
class Resposta:
    status_code: int = 200
    content: bytes = b"<html>ok</html>"
    url: str = URL
    elapsed: timedelta = timedelta(milliseconds=640)
    headers: Cabecalhos = field(
        default_factory=lambda: Cabecalhos([("Retry-After", "30"), ("X-Vazio", None)])
    )


class SessaoFalsa:
    def __init__(self, resposta: Resposta | None = None, erro: Exception | None = None) -> None:
        self.resposta = resposta or Resposta()
        self.erro = erro
        self.pedidos: list[dict[str, object]] = []
        self.fechada = False

    async def get(
        self, url: str, *, impersonate: str, tempo_limite_s: float, seguir_redirecionamentos: bool
    ) -> RespostaHttp:
        self.pedidos.append(
            {
                "url": url,
                "impersonate": impersonate,
                "timeout": tempo_limite_s,
                "redirects": seguir_redirecionamentos,
            }
        )
        if self.erro is not None:
            raise self.erro
        return self.resposta

    async def close(self) -> None:
        self.fechada = True


async def test_converte_a_resposta_em_fetch_result() -> None:
    sessao = SessaoFalsa(Resposta(status_code=429, url=URL + "?redirecionada=1"))
    f = CurlCffiFetcher(impersonate="chrome110", timeout_s=12.5, sessao=sessao)
    r = await f.fetch(URL)
    assert (r.url, r.status, r.body) == (URL, 429, b"<html>ok</html>")
    assert r.url_final == URL + "?redirecionada=1"
    assert r.duracao_s == pytest.approx(0.64)
    assert r.headers == {"Retry-After": "30"}
    assert r.cabecalho("retry-after") == "30"
    assert sessao.pedidos == [
        {"url": URL, "impersonate": "chrome110", "timeout": 12.5, "redirects": True}
    ]
    assert f.calls == [URL]


@pytest.mark.parametrize(
    "erro",
    [
        cx.Timeout("tempo esgotado"),
        cx.ConnectionError("conexão recusada"),
        cx.DNSError("nome não resolvido"),
        cx.SSLError("tls"),
        cx.RequestException("outro erro do cliente"),
    ],
)
async def test_erro_do_cliente_vira_erro_de_rede(erro: Exception) -> None:
    f = CurlCffiFetcher(sessao=SessaoFalsa(erro=erro))
    with pytest.raises(ErroDeRede, match=type(erro).__name__):
        await f.fetch(URL)


async def test_erro_que_nao_e_do_cliente_nao_e_mascarado() -> None:
    f = CurlCffiFetcher(sessao=SessaoFalsa(erro=KeyError("bug")))
    with pytest.raises(KeyError):
        await f.fetch(URL)


async def test_sessao_injetada_nao_e_fechada_pelo_fetcher() -> None:
    sessao = SessaoFalsa()
    f = CurlCffiFetcher(sessao=sessao)
    await f.fetch(URL)
    await f.fechar()
    assert not sessao.fechada


async def test_sem_injecao_a_sessao_so_e_criada_na_primeira_busca() -> None:
    f = CurlCffiFetcher()
    await f.fechar()  # nada a fechar: nenhuma sessão foi criada
    with pytest.raises(AssertionError, match="sessão HTTP real"):  # conftest: sem rede
        await f.fetch(URL)
