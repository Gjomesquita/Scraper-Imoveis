"""Golden: spec da OLX + fixtures reduzidas = `expected.jsonl` (D46).

Cada fixture roda como a página 1 de uma busca (``run_buscas``) na URL que o meta registra
(``parametros_busca``) e com o índice pedido do meta (``pagina_pedida``, D93): assim o golden
mostra também a conferência da página servida (``canonicalUrl``, D90) e a parada por
``pageIndex`` (D91). Fixture sem URL no meta (as de caso) roda numa URL fixa da OLX; sem
``canonicalUrl`` no payload, o engine não confere o canônico.

Regrava com `UPDATE_GOLDEN=1 uv run pytest verticals/imoveis/tests/test_golden.py`
e revise o diff antes de commitar.
"""

from __future__ import annotations

import asyncio
import json
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import pytest
from scraper_engine import BuscaMontada, FakeFetcher, Pipeline, RunResult, load_spec
from scraper_engine.output import write_jsonl

AQUI = Path(__file__).parent
FIXTURES = AQUI / "fixtures" / "olx"
SPEC = AQUI.parent / "src" / "scraper_imoveis" / "sources" / "olx-imoveis.yaml"
RELOGIO = datetime(2026, 12, 7, 12, 0, 0, tzinfo=UTC)
OLX = "https://www.olx.com.br"
#: URL das fixtures de caso, que não registram a busca de origem.
URL_SEM_META = f"{OLX}/imoveis/fixture"
CASOS = sorted(p.name for p in FIXTURES.iterdir() if p.is_dir())


def meta(caso: str) -> dict[str, Any]:
    dados: dict[str, Any] = json.loads(
        (FIXTURES / caso / "page.meta.json").read_text(encoding="utf-8")
    )
    return dados


def busca_da_fixture(caso: str) -> BuscaMontada:
    """A busca que pediu a página: URL e índice pedidos, do meta (D93)."""
    m = meta(caso)
    pedido = m.get("parametros_busca") or {}
    consulta = pedido.get("consulta") or {}
    url = OLX + pedido["caminho"] if "caminho" in pedido else URL_SEM_META
    if consulta:
        url += "?" + urlencode(consulta)
    spec = load_spec(SPEC)
    assert spec.pagination is not None
    paginacao = spec.pagination.model_copy(update={"start": m.get("pagina_pedida", 1)})
    return BuscaMontada(url=url, pagination=paginacao)


def rodar(caso: str) -> tuple[RunResult, str]:
    busca = busca_da_fixture(caso)
    pagina = FIXTURES / caso / "page.html"
    pipeline = Pipeline(load_spec(SPEC), FakeFetcher({busca.url: pagina}), lambda: RELOGIO)
    resultado = asyncio.run(pipeline.run_buscas([busca], max_pages=1))
    destino = FIXTURES / caso / ".saida.tmp"
    write_jsonl(resultado.itens, destino)
    texto = destino.read_text(encoding="utf-8")
    destino.unlink()
    return resultado, texto


#: Fixtures cuja página nunca vira resultado: o canônico não confere com o pedido (D90).
REDIRECIONADAS = {"fallback_slug_inexistente"}


@pytest.mark.parametrize("caso", CASOS)
def test_golden(caso: str) -> None:
    resultado, texto = rodar(caso)
    esperado = FIXTURES / caso / "expected.jsonl"
    if os.environ.get("UPDATE_GOLDEN") == "1":
        esperado.write_text(texto, encoding="utf-8", newline="\n")
    assert esperado.exists(), "sem golden: rode com UPDATE_GOLDEN=1"
    assert texto == esperado.read_text(encoding="utf-8")
    if caso in REDIRECIONADAS:
        assert [p.tipo for p in resultado.paginas] == ["unexpected_redirect"]
    else:
        assert resultado.erros == []
    assert sum(resultado.erros_normalizacao.values()) == 0


@pytest.mark.parametrize("caso", ["aluguel_pagina_completa", "venda_pagina_completa"])
def test_pagina_completa(caso: str) -> None:
    resultado, _ = rodar(caso)
    assert len(resultado.itens) == 50
    assert resultado.itens_brutos == 57
    assert sum(resultado.descartados_por_motivo.values()) == 7
    m = meta(caso)
    assert resultado.total_anunciado == m["total_de_anuncios"]  # totalOfAds (D35)
    assert resultado.page_size == m["tamanho_pagina"]  # pageSize


# ------------------------------------------------ lote da verificação de 2026-12-10 (D87 a D93)

INJETADAS = ["lancamento_injetado_aluguel", "terrenos_pagina_completa", "comercio_pagina_completa"]


@pytest.mark.parametrize("caso", INJETADAS)
def test_lancamentos_injetados_saem_na_extracao(caso: str) -> None:
    """D87: os 7 injetados saem como ``exclude:lancamento_injetado`` e não contam na razão."""
    resultado, _ = rodar(caso)
    injetados = {str(i) for i in meta(caso)["ids_injetados"]}
    assert resultado.descartados_por_motivo == {
        "sem:listId": 7,
        "exclude:lancamento_injetado": 7,
    }
    assert len(resultado.itens) == 43
    assert not injetados & {i["codigo_na_fonte"] for i in resultado.itens}
    assert resultado.outcome == "ok"


def test_pagina_servida_por_fallback_nunca_vira_resultado() -> None:
    """D90: canônico ``/imoveis/aluguel`` para um slug inventado é ``unexpected_redirect``."""
    resultado, texto = rodar("fallback_slug_inexistente")
    assert (texto, resultado.itens, resultado.itens_brutos) == ("", [], 0)
    assert [p.tipo for p in resultado.paginas] == ["unexpected_redirect"]
    assert resultado.outcome != "ok"


def test_pagina_alem_do_teto_encerra_a_busca_sem_itens() -> None:
    """D91: ``o=101`` servido com ``pageIndex`` 100: a busca para, sem erro e sem itens."""
    resultado, texto = rodar("teto_de_pagina")
    assert (texto, resultado.itens, resultado.erros) == ("", [], [])
    assert resultado.avisos == {"pagina_diferente_da_pedida": 1}
    assert [b.stop_reason for b in resultado.buscas] == ["completed"]
