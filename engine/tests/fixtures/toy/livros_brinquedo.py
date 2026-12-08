"""Registro da vertical de brinquedo (livros) no formato de ``scraper_engine.verticais``.

Não é um pacote instalado: os testes o tornam importável (``sys.path``) e o registram
por entry point injetado ou por um ``*.dist-info`` temporário no ``PYTHONPATH``.
"""

from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field
from scraper_engine import ContextoPos, Descartar, VerticalRegistrada


class ParamsLivros(BaseModel):
    """Modelo de parâmetros de busca da vertical de brinquedo (D78)."""

    model_config = ConfigDict(extra="forbid")

    genero: Literal["ficcao", "tecnico"]
    formatos: list[Literal["brochura", "capa_dura", "ebook"]] = Field(default_factory=list)
    autor: str | None = None
    preco_min_cent: int | None = Field(default=None, ge=0)
    preco_max_cent: int | None = Field(default=None, ge=0)


def centavos_por_pagina(item: dict[str, Any], ctx: ContextoPos) -> dict[str, Any]:
    """Campo calculado declarado no ``livros.vertical.yaml``."""
    preco, paginas = item.get("preco"), item.get("paginas")
    item["centavos_por_pagina"] = round(preco / paginas, 2) if preco and paginas else None
    return item


def filtrar_autor(item: dict[str, Any], ctx: ContextoPos) -> dict[str, Any]:
    """Com ``params["autor"]``, descarta itens de outro autor."""
    autor = ctx.params.get("autor")
    if autor is not None and item.get("autor") != autor:
        raise Descartar("autor")
    return item


VERTICAL = VerticalRegistrada(
    vertical_yaml=Path(__file__).with_name("livros.vertical.yaml"),
    posprocessadores=(centavos_por_pagina, filtrar_autor),
    modelo_params=ParamsLivros,
)
