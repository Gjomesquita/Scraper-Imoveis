"""``ArquivoFetcher``: atende URLs ``file://`` lendo o arquivo local (D57). Nunca usa rede."""

from __future__ import annotations

from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import url2pathname

from scraper_engine.fetch.base import FetchResult


def caminho_de_url(url: str) -> Path:
    """Caminho local de uma URL ``file://`` (``file:///C:/x.html``, ``file:///tmp/x.html``).

    Host diferente de vazio ou ``localhost`` vira caminho UNC (``//host/...``).
    Levanta ``ValueError`` se o esquema não for ``file``.
    """
    partes = urlsplit(url)
    if partes.scheme.lower() != "file":
        raise ValueError(f"ArquivoFetcher só atende URLs file://, recebeu {url!r}")
    caminho = partes.path
    if partes.netloc and partes.netloc.lower() != "localhost":
        caminho = f"//{partes.netloc}{caminho}"
    return Path(url2pathname(caminho))


class ArquivoFetcher:
    """Lê o arquivo apontado pela URL ``file://``: status 200; arquivo ausente vira 404.

    Outros erros de leitura (permissão, por exemplo) não são mascarados: a exceção sobe.
    """

    def __init__(self) -> None:
        self.calls: list[str] = []

    async def fetch(self, url: str) -> FetchResult:
        self.calls.append(url)
        caminho = caminho_de_url(url)
        try:
            corpo = caminho.read_bytes()
        except (FileNotFoundError, NotADirectoryError, IsADirectoryError):
            return FetchResult(url=url, status=404, body=b"")
        return FetchResult(url=url, status=200, body=corpo)
