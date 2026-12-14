"""A cópia da tabela de municípios na vertical de imóveis continua igual à do front (D121 item 5).

O servidor confere a cidade com ``scraper_imoveis/dados/municipios.json`` (só nome e UF); o
formulário oferece as cidades de ``web/src/geo/dados/municipios.json``. Se as duas divergirem, a
interface ofereceria uma cidade que o servidor recusa (ou o contrário).
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from scraper_imoveis.params import ARQUIVO_MUNICIPIOS, UFS, municipios
from scraper_imoveis.postprocess import normalizar_nome

RAIZ = Path(__file__).resolve().parent.parent
DO_FRONT = RAIZ / "web" / "src" / "geo" / "dados" / "municipios.json"


def test_copia_da_vertical_e_igual_a_tabela_do_front() -> None:
    front = json.loads(DO_FRONT.read_text(encoding="utf-8"))
    vertical = json.loads(ARQUIVO_MUNICIPIOS.read_text(encoding="utf-8"))
    assert vertical == [[nome, uf] for nome, uf, *_ in front]


def test_tabela_sem_nome_normalizado_repetido_na_mesma_uf() -> None:
    """A comparação pelo nome normalizado precisa achar no máximo um município por UF."""
    linhas = json.loads(ARQUIVO_MUNICIPIOS.read_text(encoding="utf-8"))
    pares = Counter((uf, normalizar_nome(nome)) for nome, uf in linhas)
    assert [p for p, n in pares.items() if n > 1] == []
    assert len(municipios()) == len(linhas)
    assert {uf for _, uf in linhas} == UFS
