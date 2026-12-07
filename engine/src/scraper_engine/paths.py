"""Acesso a valores aninhados por caminho pontilhado próprio (``images.0.original``)."""

from __future__ import annotations

from typing import Any


def get_path(obj: Any, path: str) -> Any:
    """Segue ``path`` em dicts (por chave) e listas (por índice não negativo).

    Devolve ``None`` se qualquer passo do caminho não existir.
    """
    if not path:
        return None
    for parte in path.split("."):
        if isinstance(obj, dict):
            obj = obj.get(parte)
        elif isinstance(obj, list):
            if not parte.isdigit():
                return None
            indice = int(parte)
            if indice >= len(obj):
                return None
            obj = obj[indice]
        else:
            return None
        if obj is None:
            return None
    return obj
