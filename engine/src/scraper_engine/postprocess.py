"""Ponto de extensão de pós-processamento dos itens normalizados.

Um pós-processador é uma função ``(item, ctx) -> item`` aplicada pelo ``Pipeline`` a cada
item, em ordem, depois da normalização. Ele pode alterar o dicionário recebido ou devolver
outro; para descartar o item, levanta ``Descartar(motivo)``. É por aqui que as camadas de
cima aplicam regras próprias sem que o engine as conheça.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any


class Descartar(Exception):
    """Levantada por um pós-processador para tirar o item da saída.

    O item é contado em ``RunResult.descartados_por_motivo["pos:<motivo>"]``.
    """

    def __init__(self, motivo: str) -> None:
        super().__init__(motivo)
        self.motivo = motivo


@dataclass(frozen=True)
class ContextoPos:
    """O que o pós-processador recebe além do item: parâmetros da run e a origem."""

    params: Mapping[str, Any]
    fonte: str
    vertical: str


PosProcessador = Callable[[dict[str, Any], ContextoPos], dict[str, Any]]
