"""``CurlCffiFetcher``: busca http(s) com ``curl_cffi`` imitando um navegador (D73).

A sessão é injetável: os testes passam um objeto com ``request`` assíncrono e nunca abrem
socket. Sem injeção, uma ``curl_cffi.requests.AsyncSession`` é criada na primeira busca
(dentro do loop) e fechada por ``fechar``.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import timedelta
from typing import Protocol

from scraper_engine.fetch.base import ErroDeRede, FetchResult


class RespostaHttp(Protocol):
    """O que o fetcher lê da resposta do cliente."""

    @property
    def status_code(self) -> int: ...
    @property
    def content(self) -> bytes: ...
    @property
    def url(self) -> str: ...
    @property
    def elapsed(self) -> timedelta: ...
    @property
    def headers(self) -> _Cabecalhos: ...


class _Cabecalhos(Protocol):
    def items(self) -> Iterable[tuple[str, str | None]]: ...


class SessaoHttp(Protocol):
    """Sessão HTTP assíncrona mínima (a ``AsyncSession`` adaptada, ou um dublê de teste)."""

    async def get(
        self, url: str, *, impersonate: str, tempo_limite_s: float, seguir_redirecionamentos: bool
    ) -> RespostaHttp: ...

    async def close(self) -> None: ...


class _SessaoCurl:
    """Adapta ``curl_cffi.requests.AsyncSession`` a ``SessaoHttp``."""

    def __init__(self) -> None:
        from curl_cffi.requests import AsyncSession

        self._sessao: AsyncSession = AsyncSession()  # type: ignore[type-arg]

    async def get(
        self, url: str, *, impersonate: str, tempo_limite_s: float, seguir_redirecionamentos: bool
    ) -> RespostaHttp:
        resposta: RespostaHttp = await self._sessao.get(
            url,
            impersonate=impersonate,
            timeout=tempo_limite_s,
            allow_redirects=seguir_redirecionamentos,
        )
        return resposta

    async def close(self) -> None:
        await self._sessao.close()


def _erros_do_cliente() -> tuple[type[BaseException], ...]:
    from curl_cffi import CurlError

    return (CurlError,)


class CurlCffiFetcher:
    """``Fetcher`` http(s) sobre ``curl_cffi``; erro do cliente vira ``ErroDeRede``.

    Segue redirecionamentos (a URL final vai em ``url_final`` para o ``Guard`` conferir
    hosts e prefixos) e não lança por status HTTP: a classificação é do ``Guard``.
    """

    def __init__(
        self,
        *,
        impersonate: str = "chrome110",
        timeout_s: float = 30.0,
        sessao: SessaoHttp | None = None,
    ) -> None:
        self.impersonate = impersonate
        self.timeout_s = timeout_s
        self._sessao = sessao
        self._propria = sessao is None
        self.calls: list[str] = []

    def _sessao_ativa(self) -> SessaoHttp:
        if self._sessao is None:
            self._sessao = _SessaoCurl()
        return self._sessao

    async def fetch(self, url: str) -> FetchResult:
        self.calls.append(url)
        sessao = self._sessao_ativa()
        try:
            r = await sessao.get(
                url,
                impersonate=self.impersonate,
                tempo_limite_s=self.timeout_s,
                seguir_redirecionamentos=True,
            )
        except _erros_do_cliente() as exc:
            raise ErroDeRede(f"{type(exc).__name__}: {exc}") from exc
        cabecalhos = {k: v for k, v in r.headers.items() if v is not None}
        return FetchResult(
            url=url,
            status=r.status_code,
            body=r.content,
            headers=cabecalhos,
            url_final=str(r.url) if r.url else None,
            duracao_s=r.elapsed.total_seconds(),
        )

    async def fechar(self) -> None:
        """Fecha a sessão criada pelo próprio fetcher (a injetada é de quem injetou)."""
        if self._propria and self._sessao is not None:
            await self._sessao.close()
            self._sessao = None
