"""Ponta a ponta em processo: ``scraper-engine scrape --spec olx-imoveis.yaml --params ...`` sem
``--url`` (S5b: D77 a D82), com a vertical de imóveis instalada (entry point, D55).

**Sem rede.** O fetcher http(s) é um ``FakeFetcher`` injetado no ``main`` do CLI, servindo as
fixtures reduzidas em URLs ``https://www.olx.com.br/...`` sintéticas; o ``CurlCffiFetcher`` é
trocado por um que falha se for criado; o relógio é falso (nenhuma espera real).

``min_bytes`` (D76): a spec exige 200000 bytes por página e as fixtures reduzidas são menores;
cada corpo servido é completado com um comentário HTML até ``min_bytes`` (a spec não muda).

``pageIndex`` (D91): as fixtures do primeiro lote são todas da página 1; servidas como página
``n`` de uma busca, o ``pageIndex`` do corpo vira ``n`` (``servida``). As dos lotes ao vivo
(com ``pagina_pedida`` no meta) são servidas como estão.

``canonicalUrl`` (D90): as fixtures do lote de 2026-12-10 são de buscas por UF, que a D121
substituiu pela busca por cidade. Quando uma delas faz o papel de uma página da busca de uma
cidade, o ``canonicalUrl`` do corpo vira o caminho pedido (``canonico_do_pedido``); o assunto
do teste é outro (D87, D91, D92), e a conferência do canônico tem testes próprios.
"""

from __future__ import annotations

import io
import json
import random
import re
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest
from scraper_engine import FakeFetcher, load_spec
from scraper_engine.cli import main

RAIZ = Path(__file__).resolve().parent.parent
VERTICAL = RAIZ / "verticals" / "imoveis"
SPEC = VERTICAL / "src" / "scraper_imoveis" / "sources" / "olx-imoveis.yaml"
FIXTURES = VERTICAL / "tests" / "fixtures" / "olx"
MIN_BYTES = load_spec(SPEC).fetch.guards.min_bytes
_PAGE_INDEX = re.compile(rb'pageIndex\\":\d+')
OLX = "https://www.olx.com.br/imoveis"


def cidades_de(*casos: str) -> list[dict[str, str]]:
    """``cidades`` (D120 item 1) com todos os pares (UF, cidade) do golden das fixtures: o
    filtro não descarta nenhum item por cidade (só com ``--url``, que não monta buscas)."""
    pares: dict[tuple[str, str], None] = {}
    for caso in casos:
        golden = FIXTURES / caso / "expected_imoveis.jsonl"
        for linha in golden.read_text(encoding="utf-8").splitlines():
            item = json.loads(linha)
            pares[(item["uf"], item["cidade"])] = None
    return [{"uf": uf, "nome": nome} for uf, nome in pares]


class RelogioFalso:
    def __init__(self) -> None:
        self.t = 1_800_000_000.0

    def agora(self) -> float:
        return self.t

    async def dormir(self, segundos: float) -> None:
        self.t += max(0.0, segundos)


class SemRede:
    """Substitui o ``CurlCffiFetcher``: criar um cliente de rede neste teste é erro."""

    def __init__(self, *_: Any, **__: Any) -> None:
        raise AssertionError("o teste tentou criar o cliente HTTP real")


@pytest.fixture(autouse=True)
def _sem_rede(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("scraper_engine.cli.CurlCffiFetcher", SemRede)


def acolchoa(caso: str) -> bytes:
    corpo = (FIXTURES / caso / "page.html").read_bytes()
    enchimento = b"." * max(0, MIN_BYTES - len(corpo))
    return corpo + b"<!-- enchimento de teste: min_bytes da spec (D76) " + enchimento + b" -->"


def servida(caso: str, url: str, canonico_do_pedido: bool = False) -> bytes:
    """Corpo acolchoado; nas fixtures do primeiro lote, ``pageIndex`` = valor de ``o`` (D91).
    Com ``canonico_do_pedido``, o ``canonicalUrl`` das fixtures ao vivo vira o caminho pedido."""
    corpo = acolchoa(caso)
    meta = json.loads((FIXTURES / caso / "page.meta.json").read_text(encoding="utf-8"))
    if "pagina_pedida" in meta:
        if canonico_do_pedido:
            antigo = f"https://www.fixture.invalid{meta['caminho_canonico']}"
            novo = f"https://www.fixture.invalid{urlsplit(url).path}"
            assert antigo.encode() in corpo, caso
            corpo = corpo.replace(antigo.encode(), novo.encode())
        return corpo
    pedido = parse_qs(urlsplit(url).query).get("o", ["1"])[0]
    corpo, n = _PAGE_INDEX.subn(b'pageIndex\\":' + pedido.encode(), corpo)
    assert n == 1, caso
    return corpo


def scrape(
    params: dict[str, Any],
    paginas: dict[str, str],
    *args: str,
    canonico_do_pedido: bool = False,
) -> tuple[int, list[dict[str, Any]], dict[str, Any], FakeFetcher]:
    fetcher = FakeFetcher({u: servida(c, u, canonico_do_pedido) for u, c in paginas.items()})
    out, err = io.BytesIO(), io.StringIO()
    codigo = main(
        ["scrape", "--spec", str(SPEC), "--params", json.dumps(params), *args],
        stdout=out,
        stderr=err,
        stdin=io.StringIO(""),
        fetcher_http=fetcher,
        relogio=RelogioFalso(),
        rng=random.Random(1),  # noqa: S311
    )
    itens = [json.loads(x) for x in out.getvalue().decode("utf-8").splitlines()]
    registros = [json.loads(x) for x in err.getvalue().splitlines()]
    stats = [r for r in registros if r.get("tipo") == "estatisticas"]
    assert len(stats) == 1, registros
    return codigo, itens, stats[0], fetcher


def test_params_montam_a_busca_paginam_e_filtram() -> None:
    """D121: uma busca por tipo e cidade, com a cidade na URL; 2 páginas por busca."""
    url = f"{OLX}/aluguel/apartamentos/estado-sp/sao-paulo?ps=1500&pe=4000"
    paginas = {
        url: "aluguel_pagina_completa",
        f"{url}&o=2": "preco_anterior",
        f"{url}&o=3": "condominio_zero",
    }
    params = {
        "finalidade": "aluguel",
        "cidades": [{"uf": "sp", "nome": "sao paulo"}],
        "tipos": ["apartamento"],
        "preco_min_cent": 150000,
        "preco_max_cent": 400000,
        "quartos_min": 2,
    }
    codigo, itens, stats, fetcher = scrape(params, paginas)
    assert codigo == 0
    assert fetcher.calls == [url, f"{url}&o=2"]
    assert (stats["outcome"], stats["stop_reason"]) == ("ok", "max_pages")
    assert [b["url"] for b in stats["buscas"]] == [url]
    assert itens
    assert {(i["uf"], i["cidade"]) for i in itens} == {("SP", "São Paulo")}
    assert all(i["finalidade"] == "aluguel" for i in itens)
    assert all(i["atributos"]["quartos"] >= 2 for i in itens)
    ids = [i["codigo_na_fonte"] for i in itens]
    assert len(ids) == len(set(ids))
    assert stats["erros_schema"] == {}


def test_max_pages_e_duas_buscas_por_tipo() -> None:
    apto = f"{OLX}/venda/apartamentos/estado-sp/santos"
    casa = f"{OLX}/venda/casas/estado-sp/santos"
    paginas = {
        apto: "venda_pagina_completa",
        f"{apto}?o=2": "venda_valor_alto",
        f"{apto}?o=3": "preco_anterior",
        casa: "venda_valor_alto",
    }
    params = {
        "finalidade": "venda",
        "cidades": [{"uf": "SP", "nome": "Santos"}],
        "tipos": ["apartamento", "casa"],
    }
    codigo, itens, stats, fetcher = scrape(params, paginas, "--max-pages", "2")
    assert codigo == 0
    assert fetcher.calls == [apto, f"{apto}?o=2", casa]
    # sem --max-pages, o teto é o da spec: 2 (D121 item 4)
    _, _, _, padrao = scrape(params, paginas)
    assert padrao.calls == fetcher.calls
    assert [b["stop_reason"] for b in stats["buscas"]] == ["max_pages", "completed"]
    assert len(itens) == len({i["codigo_na_fonte"] for i in itens})
    assert stats["duplicados"] > 0


# ---------------------------------------------------------------- verificação de 2026-12-10


def test_lancamentos_injetados_nao_saem_na_busca() -> None:
    """D87: a página real com os 7 lançamentos injetados devolve só os 43 aluguéis. A página é
    de uma busca por UF (2026-12-10): roda por ``--url``, com os parâmetros só nos filtros."""
    url = f"{OLX}/aluguel/apartamentos/estado-sp"
    params = {
        "finalidade": "aluguel",
        "cidades": cidades_de("lancamento_injetado_aluguel"),
        "tipos": ["apartamento"],
    }
    codigo, itens, stats, _ = scrape(params, {url: "lancamento_injetado_aluguel"}, "--url", url)
    assert codigo == 0
    assert stats["outcome"] == "ok"
    assert stats["descartados_por_motivo"]["exclude:lancamento_injetado"] == 7
    golden = FIXTURES / "lancamento_injetado_aluguel" / "expected_imoveis.jsonl"
    esperado = [json.loads(x) for x in golden.read_text(encoding="utf-8").splitlines()]
    sem = [{k: v for k, v in i.items() if k != "coletado_em"} for i in itens]
    assert sem == [{k: v for k, v in i.items() if k != "coletado_em"} for i in esperado]


def test_fallback_silencioso_por_url_nao_vira_resultado() -> None:
    """D90: slug de cidade inventado servido com o Brasil inteiro é ``unexpected_redirect``."""
    url = f"{OLX}/aluguel/estado-sp/sao-paulo-e-regiao/outras-cidades/cidade-inexistente-xyz"
    codigo, itens, stats, fetcher = scrape({}, {url: "fallback_slug_inexistente"}, "--url", url)
    assert fetcher.calls == [url]
    assert itens == []
    assert stats["falhas_por_tipo"] == {"unexpected_redirect": 1}
    assert (codigo, stats["outcome"]) == (2, "failed")  # D53


def test_teto_de_pagina_encerra_a_busca() -> None:
    """D91: a página 2 servida com ``pageIndex`` 100 encerra a busca sem ser aproveitada."""
    url = f"{OLX}/aluguel/estado-sp/sao-paulo"
    paginas = {url: "aluguel_pagina_completa", f"{url}?o=2": "teto_de_pagina"}
    params = {"finalidade": "aluguel", "cidades": [{"uf": "SP", "nome": "São Paulo"}]}
    codigo, itens, stats, fetcher = scrape(params, paginas, canonico_do_pedido=True)
    assert codigo == 0
    assert fetcher.calls == [url, f"{url}?o=2"]
    assert stats["avisos"] == {"pagina_diferente_da_pedida": 1}
    assert (stats["outcome"], stats["stop_reason"]) == ("ok", "completed")
    assert len(itens) == 14  # os de São Paulo na página 1


def test_terreno_por_url_sai_como_venda() -> None:
    """D92: com --url na listagem de terrenos, os itens saem como venda."""
    url = f"{OLX}/terrenos/estado-sp"
    codigo, itens, stats, _ = scrape({}, {url: "terrenos_pagina_completa"}, "--url", url)
    assert (codigo, stats["outcome"], len(itens)) == (0, "ok", 43)
    assert {(i["finalidade"], i["atributos"]["tipo_imovel"]) for i in itens} == {
        ("venda", "terreno")
    }


def test_terreno_por_params_monta_o_caminho_proprio() -> None:
    """D92 + D94: ``--params`` com terreno pede /imoveis/terrenos/estado-sp/santos (sem o
    segmento da finalidade) e os itens saem como venda; com apartamento junto, uma busca por
    tipo (D80)."""
    terrenos = f"{OLX}/terrenos/estado-sp/santos"
    params: dict[str, Any] = {
        "finalidade": "venda",
        "cidades": [{"uf": "SP", "nome": "Santos"}],
        "tipos": ["terreno"],
    }
    paginas = {terrenos: "terrenos_pagina_completa"}
    codigo, itens, stats, fetcher = scrape(
        params, paginas, "--max-pages", "1", canonico_do_pedido=True
    )
    assert fetcher.calls == [terrenos]
    assert (codigo, stats["outcome"], len(itens)) == (0, "ok", 16)  # os 16 de Santos
    assert {(i["finalidade"], i["atributos"]["tipo_imovel"]) for i in itens} == {
        ("venda", "terreno")
    }

    params["tipos"] = ["apartamento", "terreno"]
    _, _, _, fetcher = scrape(params, paginas, "--max-pages", "1", canonico_do_pedido=True)
    assert fetcher.calls == [f"{OLX}/venda/apartamentos/estado-sp/santos", terrenos]
