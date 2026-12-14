"""Resultado de uma run do pipeline."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

#: Desfecho de uma run (D56, D59). Os ``skipped_*`` do S2 entram na S5, com disjuntor e orçamento.
Outcome = Literal["ok", "ok_empty_verified", "ok_empty_filtered", "partial", "failed"]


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

    @property
    def outcome(self) -> Outcome:
        """Desfecho da run (D56); zero itens só é sucesso se o payload declarar total 0.

        - ``ok``: há itens e nenhum erro;
        - ``partial``: há itens, mas houve erro (página ou pós-processador, ver ``erros``);
        - ``ok_empty_verified``: zero itens, nenhum erro e ``total_anunciado == 0``;
        - ``ok_empty_filtered``: zero itens, nenhum erro, e os itens extraídos foram todos
          descartados por pós-processadores com ``Descartar`` (filtro da vertical, D59);
        - ``failed``: zero itens e houve erro, ou zero itens sem total 0 declarado (S2-5).
        """
        if self.itens:
            return "partial" if self.erros else "ok"
        if self.erros:
            return "failed"
        if self.total_anunciado == 0:
            return "ok_empty_verified"
        if self.descartados_pos > 0:
            return "ok_empty_filtered"
        return "failed"

    @property
    def descartados_pos(self) -> int:
        """Itens descartados de propósito por pós-processadores (``pos:<motivo>``)."""
        return sum(n for k, n in self.descartados_por_motivo.items() if k.startswith("pos:"))
