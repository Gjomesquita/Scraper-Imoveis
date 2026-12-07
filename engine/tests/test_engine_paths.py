"""Testes do acesso por caminho pontilhado."""

from typing import Any

import pytest
from scraper_engine.paths import get_path

DADOS: dict[str, Any] = {
    "a": {"b": {"c": 1}},
    "imgs": [{"u": "x"}, {"u": "y"}],
    "zero": 0,
    "nulo": None,
    "lista": [[1, 2], [3]],
}


@pytest.mark.parametrize(
    "caminho, esperado",
    [
        ("a.b.c", 1),
        ("imgs.0.u", "x"),
        ("imgs.1.u", "y"),
        ("lista.0.1", 2),
        ("zero", 0),
        ("imgs.2.u", None),
        ("imgs.-1.u", None),
        ("imgs.x", None),
        ("a.z.c", None),
        ("nulo.x", None),
        ("a.b.c.d", None),
        ("", None),
    ],
)
def test_get_path(caminho: str, esperado: object) -> None:
    assert get_path(DADOS, caminho) == esperado
