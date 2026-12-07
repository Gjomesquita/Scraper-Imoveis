"""Resultado de uma run do pipeline."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class PageResult:
    """O que aconteceu com uma página."""

    url: str
    status: int
    itens_brutos: int = 0
    itens: int = 0
    erro: str | None = None


@dataclass
class RunResult:
    """Itens normalizados e as estatísticas/erros da run."""

    itens: list[dict[str, Any]] = field(default_factory=list)
    paginas: list[PageResult] = field(default_factory=list)
    itens_brutos: int = 0
    descartados_por_motivo: dict[str, int] = field(default_factory=dict)
    erros_normalizacao: dict[str, int] = field(default_factory=dict)
    enum_default_por_campo: dict[str, int] = field(default_factory=dict)
    # "<campo>:<problema>" -> ocorrências; só é preenchido quando o Pipeline tem VerticalSpec.
    erros_schema: dict[str, int] = field(default_factory=dict)
    total_anunciado: int | None = None
    page_size: int | None = None
    erros: list[str] = field(default_factory=list)

    @property
    def n_paginas(self) -> int:
        return len(self.paginas)

    @property
    def status_http(self) -> dict[str, int]:
        """Status HTTP por URL de página."""
        return {p.url: p.status for p in self.paginas}

    @property
    def ok(self) -> bool:
        """Verdadeiro se nenhuma página falhou."""
        return not self.erros
