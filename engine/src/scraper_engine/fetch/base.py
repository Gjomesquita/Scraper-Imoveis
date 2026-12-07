"""Contrato de busca de páginas e um fetcher falso para testes."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from scraper_engine.errors import EngineError


class ErroDeRede(EngineError):
    """O cliente HTTP não obteve resposta (tempo esgotado, DNS, conexão, TLS).

    Todo ``Fetcher`` de rede converte as exceções do seu cliente nesta (S2, seção 3).
    """


@dataclass(frozen=True)
class FetchResult:
    """Resposta de uma busca: URL pedida, status HTTP, corpo em bytes e cabeçalhos.

    ``url_final`` é a URL depois dos redirecionamentos (nula se o fetcher não informa);
    ``duracao_s`` é o tempo da resposta medido pelo cliente (nulo se não informado).
    """

    url: str
    status: int
    body: bytes
    headers: Mapping[str, str] = field(default_factory=dict)
    url_final: str | None = None
    duracao_s: float | None = None

    def cabecalho(self, nome: str) -> str | None:
        """Valor do cabeçalho ``nome`` sem diferenciar maiúsculas (nulo se ausente)."""
        alvo = nome.lower()
        for chave, valor in self.headers.items():
            if chave.lower() == alvo:
                return valor
        return None

    @property
    def text(self) -> str:
        """Corpo decodificado como UTF-8 (bytes inválidos viram U+FFFD)."""
        return self.body.decode("utf-8", errors="replace")


class Fetcher(Protocol):
    """Qualquer objeto capaz de buscar uma URL de forma assíncrona."""

    async def fetch(self, url: str) -> FetchResult: ...


Sleep = Callable[[float], Awaitable[None]]


class FakeFetcher:
    """Fetcher de testes: mapeia URL -> arquivo, bytes ou texto. Nunca usa rede.

    URL desconhecida responde 404 com corpo vazio. ``statuses`` sobrescreve o status
    por URL; ``delay`` simula latência via ``sleep`` injetável (testes não esperam de verdade).
    """

    def __init__(
        self,
        responses: Mapping[str, str | bytes | Path],
        *,
        status: int = 200,
        statuses: Mapping[str, int] | None = None,
        headers: Mapping[str, str] | None = None,
        delay: float = 0.0,
        sleep: Sleep = asyncio.sleep,
    ) -> None:
        self._responses = dict(responses)
        self._status = status
        self._statuses = dict(statuses or {})
        self._headers = dict(headers or {})
        self._delay = delay
        self._sleep = sleep
        self.calls: list[str] = []

    async def fetch(self, url: str) -> FetchResult:
        self.calls.append(url)
        if self._delay > 0:
            await self._sleep(self._delay)
        if url not in self._responses:
            return FetchResult(url=url, status=404, body=b"", headers=dict(self._headers))
        conteudo = self._responses[url]
        if isinstance(conteudo, Path):
            corpo = conteudo.read_bytes()
        elif isinstance(conteudo, str):
            corpo = conteudo.encode("utf-8")
        else:
            corpo = conteudo
        return FetchResult(
            url=url,
            status=self._statuses.get(url, self._status),
            body=corpo,
            headers=dict(self._headers),
        )
