"""Registro da vertical de brinquedo (livros) no formato de ``scraper_engine.verticais``.

Não é um pacote instalado: os testes o tornam importável (``sys.path``) e o registram
por entry point injetado ou por um ``*.dist-info`` temporário no ``PYTHONPATH``.
"""

from pathlib import Path
from typing import Any

from scraper_engine import ContextoPos, Descartar, VerticalRegistrada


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
)
