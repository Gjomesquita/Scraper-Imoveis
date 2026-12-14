"""Saída JSONL: UTF-8, sem escape de não-ASCII, separadores compactos, ordem estável."""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any


def dumps_line(item: Mapping[str, Any]) -> str:
    """Uma linha JSON (sem o ``\\n`` final), preservando a ordem de inserção das chaves."""
    return json.dumps(item, ensure_ascii=False, separators=(",", ":"))


def write_jsonl(itens: Iterable[Mapping[str, Any]], destino: str | Path) -> int:
    """Grava um item por linha, cada uma terminada em ``\\n``; devolve quantos itens."""
    n = 0
    with Path(destino).open("w", encoding="utf-8", newline="\n") as f:
        for item in itens:
            f.write(dumps_line(item) + "\n")
            n += 1
    return n
