"""Tipos de falha (``Kind``) e classificação de uma resposta (S2, seção 3; D35).

A classificação de transporte olha status, cabeçalhos, URL final, tamanho e o começo do
corpo. A de conteúdo (itens, total, razão de válidos) é feita pelo pipeline e entra no
``Guard`` pelo callback ``validar``, para o disjuntor registrar um só resultado por requisição.
"""

from __future__ import annotations

import email.utils
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from urllib.parse import urlsplit

from scraper_engine.fetch.base import FetchResult
from scraper_engine.spec.models import GuardsSpec, SourceSpec

#: O corpo é lido só até aqui para procurar marcadores de bloqueio (S2, seção 3).
LIMITE_MARCADORES = 200_000

#: Teto de um ``Retry-After`` (S2, 4.2).
TETO_RETRY_AFTER_S = 21_600.0


class Kind(StrEnum):
    """Classificação de uma requisição (valores do ``CHECK`` de ``requisicao_log.tipo``)."""

    OK = "ok"
    NETWORK = "network"
    RATE_LIMITED = "rate_limited"
    BLOCKED = "blocked"
    SERVER_ERROR = "server_error"
    CLIENT_ERROR = "client_error"
    UNEXPECTED_REDIRECT = "unexpected_redirect"
    PAYLOAD_MISSING = "payload_missing"
    LAYOUT_BROKEN = "layout_broken"


@dataclass(frozen=True)
class Classificacao:
    """Resultado da classificação: tipo, ``Retry-After`` (s) e o motivo legível da falha."""

    kind: Kind
    retry_after: float | None = None
    motivo: str | None = None

    @property
    def ok(self) -> bool:
        return self.kind is Kind.OK


OK = Classificacao(Kind.OK)


def parse_retry_after(
    valor: str | None, agora: float, teto: float = TETO_RETRY_AFTER_S
) -> float | None:
    """``Retry-After`` em segundos: inteiro ou data HTTP. Inválido vira ``None``; data
    passada vira 0; teto de 6 h (S2, 4.2)."""
    if not valor:
        return None
    v = valor.strip()
    if v.isdigit():
        return min(float(v), teto)
    try:
        quando = email.utils.parsedate_to_datetime(v)
    except (TypeError, ValueError, IndexError):
        return None
    if quando.tzinfo is None:
        return None
    return min(max(0.0, quando.timestamp() - agora), teto)


def host_de(url: str) -> str:
    """Host da URL em minúsculas (vazio se não houver)."""
    return (urlsplit(url).hostname or "").lower()


def hosts_permitidos(spec: SourceSpec) -> frozenset[str]:
    """Hosts aceitos para URLs pedidas e finais: ``guards.allowed_hosts`` ou, sem ele, o host
    da ``base_url``. Vazio quando a spec não declara nenhum dos dois (sem verificação)."""
    hosts = spec.fetch.guards.allowed_hosts
    if hosts:
        return frozenset(h.lower() for h in hosts)
    if spec.base_url and host_de(spec.base_url):
        return frozenset({host_de(spec.base_url)})
    return frozenset()


def _marcador(corpo: bytes, marcadores: Sequence[str]) -> str | None:
    if not marcadores:
        return None
    texto = corpo[:LIMITE_MARCADORES].decode("utf-8", errors="replace").lower()
    for m in marcadores:
        if m.lower() in texto:
            return m
    return None


def classifica(
    resp: FetchResult,
    guards: GuardsSpec,
    agora: float,
    *,
    hosts: frozenset[str] = frozenset(),
    transporte: bool = True,
    verifica_caminho: bool = True,
) -> Classificacao:
    """Classifica a resposta, nesta ordem (S2, seção 3): marcador de bloqueio (vale mesmo
    com 200), 429, 403, 5xx, outros 4xx, outros não 2xx, redirecionamento, tamanho.

    ``transporte=False`` (``file://``, D68) pula hosts, prefixos de caminho e ``min_bytes``.
    ``verifica_caminho=False`` (robots.txt) pula prefixos de caminho e ``min_bytes``.
    """
    marcador = _marcador(resp.body, guards.block_markers)
    if marcador is not None:
        return Classificacao(Kind.BLOCKED, motivo=f"bloqueio: marcador {marcador!r} no corpo")
    status = resp.status
    retry_after = parse_retry_after(resp.cabecalho("Retry-After"), agora)
    http = f"HTTP {status}"
    if status == 429:
        return Classificacao(Kind.RATE_LIMITED, retry_after, http)
    if status == 403:
        return Classificacao(Kind.BLOCKED, motivo=http)
    if status >= 500:
        return Classificacao(Kind.SERVER_ERROR, retry_after, http)
    if status >= 400:
        return Classificacao(Kind.CLIENT_ERROR, motivo=http)
    if not 200 <= status < 300:
        # 1xx ou 3xx não seguido: o destino não é a página pedida.
        return Classificacao(Kind.UNEXPECTED_REDIRECT, motivo=http)
    if not transporte:
        return OK
    final = resp.url_final or resp.url
    if hosts and host_de(final) not in hosts:
        return Classificacao(
            Kind.UNEXPECTED_REDIRECT, motivo=f"redirecionamento para host fora da spec: {final}"
        )
    if not verifica_caminho:
        return OK
    prefixos = guards.allowed_path_prefixes
    if prefixos and not any(urlsplit(final).path.startswith(p) for p in prefixos):
        return Classificacao(
            Kind.UNEXPECTED_REDIRECT, motivo=f"redirecionamento para caminho fora da spec: {final}"
        )
    if len(resp.body) < guards.min_bytes:
        return Classificacao(
            Kind.PAYLOAD_MISSING,
            motivo=f"corpo com {len(resp.body)} bytes, abaixo de min_bytes ({guards.min_bytes})",
        )
    return OK
