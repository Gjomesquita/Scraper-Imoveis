"""D117 item 3: os nomes de cidade da OLX batem com a tabela de municípios do front.

O seletor de município do front envia o nome da tabela (``web/src/geo/dados/municipios.json``),
e o filtro de cidade da vertical (D20) compara esse nome com o ``cidade`` que a OLX devolve,
depois de ``normalizar_nome``. Se um nome da OLX não existir na tabela para a mesma UF, a
pessoa não consegue escolher aquela cidade e o filtro descartaria as ofertas dela.

Teste local: usa só as fixtures reduzidas já versionadas, sem requisição à OLX.
"""

from __future__ import annotations

import json
from pathlib import Path

from scraper_imoveis.postprocess import normalizar_nome

RAIZ = Path(__file__).resolve().parent.parent
TABELA = RAIZ / "web" / "src" / "geo" / "dados" / "municipios.json"
FIXTURES = RAIZ / "verticals" / "imoveis" / "tests" / "fixtures" / "olx"


def _tabela() -> set[tuple[str, str]]:
    linhas = json.loads(TABELA.read_text(encoding="utf-8"))
    return {(normalizar_nome(nome), uf) for nome, uf, *_ in linhas}


def _cidades_das_fixtures() -> dict[tuple[str, str], str]:
    pares: dict[tuple[str, str], str] = {}
    for arquivo in sorted(FIXTURES.glob("*/expected*.jsonl")):
        for linha in arquivo.read_text(encoding="utf-8").splitlines():
            if not linha.strip():
                continue
            item = json.loads(linha)
            cidade, uf = item.get("cidade"), item.get("uf")
            if cidade and uf:
                pares.setdefault((cidade, uf), arquivo.parent.name)
    return pares


def test_ha_cidades_nas_fixtures() -> None:
    assert len(_cidades_das_fixtures()) >= 10


def test_toda_cidade_da_olx_existe_na_tabela_do_front() -> None:
    tabela = _tabela()
    faltando = {
        par: fixture
        for par, fixture in _cidades_das_fixtures().items()
        if (normalizar_nome(par[0]), par[1]) not in tabela
    }
    assert not faltando, f"cidades da OLX fora da tabela de municípios: {faltando}"
