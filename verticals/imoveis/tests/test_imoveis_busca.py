"""S5b na vertical de imóveis: URLs montadas pela spec da OLX (D78, D79, D80, D121), filtros
depois da extração sobre as fixtures (D79) e paginação da spec da OLX (D81, D82, D121).

**Sem rede.** As URLs são só comparadas como texto. A paginação roda o ``Pipeline`` com o
``Guard`` real (espaçamento, orçamento, classificação) sobre um ``FakeFetcher`` que serve as
fixtures reduzidas em URLs ``https://www.olx.com.br/...`` sintéticas, com relógio falso (nenhuma
espera real).

``min_bytes`` (D76): a spec da OLX exige 200000 bytes por página; as fixtures reduzidas têm de
6 a 66 KB. Em vez de mudar a spec, cada corpo servido é **completado com um comentário HTML**
(``acolchoa``) até ``min_bytes``; o payload e os itens não mudam. Um teste confere que, sem o
enchimento, o guarda recusa a página (``payload_missing``), ou seja, o guarda continua ligado.

``pageIndex`` (D91): as fixtures do primeiro lote são todas da página 1. Quando uma delas faz o
papel da página ``n`` de uma busca, o ``pageIndex`` do corpo servido vira ``n`` (``servida``);
sem isso a busca pararia nela com ``pagina_diferente_da_pedida``. As fixtures do lote de
2026-12-10 (com ``pagina_pedida`` no meta) são servidas como estão.
"""

from __future__ import annotations

import asyncio
import json
import random
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest
import scraper_imoveis
from scraper_engine import (
    BuscaMontada,
    FakeFetcher,
    ParamsError,
    Pipeline,
    RunResult,
    load_spec,
    load_vertical,
    prepara_buscas,
    requisicoes_previstas,
    valida_params,
)
from scraper_engine.fetch.guard import Guard
from scraper_imoveis import ParamsImoveis
from scraper_imoveis.params import params_da_busca
from scraper_imoveis.postprocess import POSPROCESSADORES, caminho_spec, caminho_vertical

FIXTURES = Path(__file__).parent / "fixtures" / "olx"
SPEC = load_spec(caminho_spec("olx-imoveis"))
VERTICAL = load_vertical(caminho_vertical())
RELOGIO = datetime(2026, 12, 7, 12, 0, 0, tzinfo=UTC)
OLX = "https://www.olx.com.br/imoveis"
T0 = 1_800_000_000.0


#: Uma cidade (D120 item 1): ela vai para a URL com a UF (D121 item 1).
SP = [{"uf": "SP", "nome": "São Paulo"}]


def buscas(params: dict[str, Any]) -> list[BuscaMontada]:
    """Buscas pelo caminho do CLI: modelo da vertical, ``params_da_busca`` e spec (D121)."""
    return prepara_buscas(SPEC, params, scraper_imoveis.VERTICAL)[1]


def urls(**params: Any) -> list[str]:
    """URLs da 1ª página de cada busca."""
    return [b.url for b in buscas(params)]


# ---------------------------------------------------------------- spec (D78, D81, D82)


def test_spec_da_olx_declara_busca_paginacao_e_identidade() -> None:
    assert SPEC.search is not None
    assert SPEC.search.nomes_expand() == ["tipos", "locais"]  # D121 item 1
    assert SPEC.search.expand_objects == {"locais": ["uf", "cidade"]}  # D121 item 2
    assert SPEC.pagination is not None
    # D121 item 4: 2 páginas por busca
    assert (SPEC.pagination.param, SPEC.pagination.start, SPEC.pagination.max_pages) == ("o", 1, 2)
    assert SPEC.identity == "codigo_na_fonte"


def test_spec_da_olx_declara_o_orcamento_da_d120() -> None:
    """D120 item 4: 18 requisições, 12 s de intervalo (jitter de 4 s mantido), 420 s, 90/h."""
    rl = SPEC.fetch.rate_limit
    assert (rl.max_requests_per_run, rl.min_delay_s, rl.jitter_s) == (18, 12, 4)
    assert (rl.max_run_s, rl.max_requests_per_hour) == (420, 90)


def test_nomes_do_search_sao_campos_do_modelo_ou_do_hook() -> None:
    """D78, D121 itens 1 e 2: marcadores, mapas, expand e consulta usam os nomes do modelo de
    parâmetros, o que ``params_da_busca`` acrescenta (``locais``) ou as chaves dos objetos de
    ``locais`` (``uf`` e ``cidade``)."""
    assert SPEC.search is not None
    citados = set(SPEC.search.params_do_caminho()) | {q.param for q in SPEC.search.query.values()}
    citados |= set(SPEC.search.nomes_expand())
    validados = valida_params(ParamsImoveis, {"finalidade": "venda", "cidades": SP})
    da_busca = params_da_busca(validados)
    chaves = {k for local in da_busca["locais"] for k in local}
    assert chaves == set(SPEC.search.expand_objects["locais"])
    assert citados <= set(ParamsImoveis.model_fields) | set(da_busca) | chaves
    assert not {"uf", "cidade", "locais"} & set(ParamsImoveis.model_fields)


# ---------------------------------------------------------------- URLs (D78, D79, D80, D121)


@pytest.mark.parametrize(
    ("params", "esperadas"),
    [
        ({"finalidade": "aluguel", "cidades": SP}, [f"{OLX}/aluguel/estado-sp/sao-paulo"]),
        (
            {"finalidade": "venda", "cidades": [{"uf": "rj", "nome": "Niterói"}]},
            [f"{OLX}/venda/estado-rj/niteroi"],
        ),
        (
            {"finalidade": "venda", "cidades": SP, "tipos": ["apartamento"]},
            [f"{OLX}/venda/apartamentos/estado-sp/sao-paulo"],
        ),
        (
            {
                "finalidade": "aluguel",
                "cidades": [{"uf": "MG", "nome": "Uberaba"}],
                "tipos": ["casa", "apartamento", "casa"],
            },
            [
                f"{OLX}/aluguel/casas/estado-mg/uberaba",
                f"{OLX}/aluguel/apartamentos/estado-mg/uberaba",
            ],
        ),
        (
            {
                "finalidade": "aluguel",
                "cidades": SP,
                "tipos": ["apartamento"],
                "preco_min_cent": 150000,
                "preco_max_cent": 400000,
            },
            [f"{OLX}/aluguel/apartamentos/estado-sp/sao-paulo?ps=1500&pe=4000"],
        ),
        (
            # centavos -> reais para fora da faixa: mínimo para baixo, máximo para cima
            {
                "finalidade": "venda",
                "cidades": SP,
                "preco_min_cent": 150099,
                "preco_max_cent": 400001,
            },
            [f"{OLX}/venda/estado-sp/sao-paulo?ps=1500&pe=4001"],
        ),
        (
            {"finalidade": "venda", "cidades": SP, "preco_max_cent": 0},
            [f"{OLX}/venda/estado-sp/sao-paulo?pe=0"],
        ),
        # D92 + D94: terreno tem caminho próprio, sem o segmento da finalidade.
        (
            {"finalidade": "venda", "cidades": SP, "tipos": ["terreno"]},
            [f"{OLX}/terrenos/estado-sp/sao-paulo"],
        ),
        (
            {
                "finalidade": "venda",
                "cidades": [{"uf": "rj", "nome": "Niterói"}],
                "tipos": ["terreno"],
                "preco_max_cent": 9_000_000,
            },
            [f"{OLX}/terrenos/estado-rj/niteroi?pe=90000"],
        ),
        (
            # D80: uma busca por tipo, cada uma no seu caminho
            {"finalidade": "venda", "cidades": SP, "tipos": ["apartamento", "terreno", "casa"]},
            [
                f"{OLX}/venda/apartamentos/estado-sp/sao-paulo",
                f"{OLX}/terrenos/estado-sp/sao-paulo",
                f"{OLX}/venda/casas/estado-sp/sao-paulo",
            ],
        ),
        (
            {
                "finalidade": "venda",
                "cidades": [{"uf": "DF", "nome": "Brasília"}],
                "preco_min_cent": 99,
            },
            [f"{OLX}/venda/estado-df/brasilia?ps=0"],
        ),
    ],
)
def test_urls_montadas(params: dict[str, Any], esperadas: list[str]) -> None:
    assert urls(**params) == esperadas


def test_filtros_depois_da_extracao_nao_entram_na_url() -> None:
    """D79: bairros, quartos, área e vagas não mudam a URL."""
    base = {"finalidade": "aluguel", "cidades": SP, "tipos": ["apartamento"]}
    com_filtros = {
        **base,
        "bairros": ["Moema"],
        "quartos_min": 2,
        "area_min_m2": 50,
        "vagas_min": 1,
    }
    assert (
        urls(**com_filtros) == urls(**base) == [f"{OLX}/aluguel/apartamentos/estado-sp/sao-paulo"]
    )


#: Cidades de divisa em duas UFs, na ordem dada (D121 item 1: uma busca por cidade).
DUAS_UFS = [
    {"uf": "RJ", "nome": "Paraty"},
    {"uf": "SP", "nome": "Ubatuba"},
    {"uf": "RJ", "nome": "Angra dos Reis"},
]


@pytest.mark.parametrize(
    ("params", "esperadas"),
    [
        # Sem tipos: uma busca por cidade, na ordem dada, cada uma com a sua UF (sem produto
        # entre UFs e cidades, D121 item 2).
        (
            {"finalidade": "aluguel", "cidades": DUAS_UFS},
            [
                f"{OLX}/aluguel/estado-rj/paraty",
                f"{OLX}/aluguel/estado-sp/ubatuba",
                f"{OLX}/aluguel/estado-rj/angra-dos-reis",
            ],
        ),
        # Com tipos: o produto tipo x cidade, o tipo por fora, terreno no seu caminho.
        (
            {
                "finalidade": "venda",
                "cidades": DUAS_UFS[:2],
                "tipos": ["apartamento", "terreno", "casa"],
                "preco_max_cent": 50_000_000,
            },
            [
                f"{OLX}/venda/apartamentos/estado-rj/paraty?pe=500000",
                f"{OLX}/venda/apartamentos/estado-sp/ubatuba?pe=500000",
                f"{OLX}/terrenos/estado-rj/paraty?pe=500000",
                f"{OLX}/terrenos/estado-sp/ubatuba?pe=500000",
                f"{OLX}/venda/casas/estado-rj/paraty?pe=500000",
                f"{OLX}/venda/casas/estado-sp/ubatuba?pe=500000",
            ],
        ),
    ],
)
def test_uma_busca_por_tipo_e_cidade(params: dict[str, Any], esperadas: list[str]) -> None:
    assert urls(**params) == esperadas


#: O primeiro monitoramento do autor: compra de casa e terreno até R$ 400 mil em 4 cidades de
#: SP e MG (D121, Consequências: 8 buscas e até 16 requisições). Nomes como a pessoa digita.
MONITORAMENTO_REAL = {
    "finalidade": "venda",
    "tipos": ["casa", "terreno"],
    "cidades": [
        {"uf": "SP", "nome": "sao bento do sapucai"},
        {"uf": "SP", "nome": "Santo Antônio do Pinhal"},
        {"uf": "MG", "nome": "PARAISÓPOLIS"},
        {"uf": "mg", "nome": "Sapucaí-Mirim"},
    ],
    "preco_max_cent": 40_000_000,
}
CIDADES_REAIS = [
    "estado-sp/sao-bento-do-sapucai",
    "estado-sp/santo-antonio-do-pinhal",
    "estado-mg/paraisopolis",
    "estado-mg/sapucai-mirim",
]


def test_urls_do_monitoramento_real_do_autor() -> None:
    """D121 item 1: casa e terreno nas 4 cidades, com ``pe=400000``; os caminhos são os da
    verificação de 2026-12-12 (``docs/fontes/olx-imoveis.md``)."""
    assert urls(**MONITORAMENTO_REAL) == [
        *(f"{OLX}/venda/casas/{c}?pe=400000" for c in CIDADES_REAIS),
        *(f"{OLX}/terrenos/{c}?pe=400000" for c in CIDADES_REAIS),
    ]
    sem_tipo = {**MONITORAMENTO_REAL, "tipos": []}
    assert urls(**sem_tipo) == [f"{OLX}/venda/{c}?pe=400000" for c in CIDADES_REAIS]
    # D121 item 4: 8 buscas x 2 páginas = 16, dentro do teto de 18 da spec.
    assert requisicoes_previstas(SPEC, len(buscas(MONITORAMENTO_REAL))) == 16


def test_monitoramento_real_guarda_os_nomes_oficiais() -> None:
    """D121 item 5: os nomes saem da tabela do IBGE, com acento e caixa oficiais."""
    validados = valida_params(ParamsImoveis, MONITORAMENTO_REAL)
    assert validados["cidades"] == [
        {"uf": "SP", "nome": "São Bento do Sapucaí"},
        {"uf": "SP", "nome": "Santo Antônio do Pinhal"},
        {"uf": "MG", "nome": "Paraisópolis"},
        {"uf": "MG", "nome": "Sapucaí-Mirim"},
    ]


def test_hook_da_busca_nao_muda_os_parametros_validados() -> None:
    """D121 item 2: ``locais`` só existe para montar a URL; os validados seguem sem ele."""
    params = {"finalidade": "aluguel", "cidades": DUAS_UFS}
    validados, _ = prepara_buscas(SPEC, params, scraper_imoveis.VERTICAL)
    assert validados == valida_params(ParamsImoveis, params)
    assert "locais" not in validados


def test_paginas_seguintes_levam_o() -> None:
    (busca,) = buscas({"finalidade": "aluguel", "cidades": SP, "preco_max_cent": 400000})
    assert [busca.url_da_pagina(n) for n in (1, 2, 3)] == [
        f"{OLX}/aluguel/estado-sp/sao-paulo?pe=4000",
        f"{OLX}/aluguel/estado-sp/sao-paulo?pe=4000&o=2",
        f"{OLX}/aluguel/estado-sp/sao-paulo?pe=4000&o=3",
    ]


@pytest.mark.parametrize(
    ("params", "trecho"),
    [
        # D85: o modelo recusa antes de a spec procurar o caminho.
        ({"finalidade": "venda", "cidades": [{"uf": "XX", "nome": "X"}]}, "27 UFs"),
        ({"finalidade": "venda", "cidades": SP, "tipos": ["outro"]}, "não tem busca própria"),
        # D92: terreno com aluguel é recusado pelo modelo, não pela spec.
        ({"finalidade": "aluguel", "cidades": SP, "tipos": ["terreno"]}, "D92"),
    ],
)
def test_valor_sem_caminho_na_spec_e_erro_de_uso(params: dict[str, Any], trecho: str) -> None:
    with pytest.raises(ParamsError, match=trecho):
        urls(**params)


def test_todas_as_urls_estao_nos_guardas_da_spec() -> None:
    """D76: host e prefixo de caminho das buscas (terreno incluído, D94) passam pelos guardas
    de destino, em todas as páginas."""
    guard = Guard(SPEC, FakeFetcher({}))
    assert SPEC.pagination is not None
    todas = [
        b.url_da_pagina(n)
        for uf, nome in (("SP", "São Paulo"), ("AC", "Rio Branco"), ("TO", "Palmas"))
        for finalidade, tipos in (
            ("venda", ["apartamento", "casa", "terreno"]),
            ("aluguel", ["apartamento", "casa"]),
            ("venda", []),
            ("aluguel", []),
        )
        for b in buscas(
            {
                "finalidade": finalidade,
                "cidades": [{"uf": uf, "nome": nome}],
                "tipos": tipos,
                "preco_max_cent": 1,
            }
        )
        for n in (1, 2, SPEC.pagination.max_pages)
    ]
    assert any("/terrenos/" in u for u in todas)
    assert all(guard.aceita(u) for u in todas)
    prefixos = SPEC.fetch.guards.allowed_path_prefixes
    assert all(u.removeprefix("https://www.olx.com.br").startswith(tuple(prefixos)) for u in todas)


# ---------------------------------------------------------------- filtros sobre as fixtures (D79)


def rodar(caso: str, params: dict[str, Any] | None = None) -> RunResult:
    url = "https://fixture.invalid/pagina"
    pipeline = Pipeline(
        SPEC,
        FakeFetcher({url: FIXTURES / caso / "page.html"}),
        lambda: RELOGIO,
        posprocessadores=POSPROCESSADORES,
        vertical=VERTICAL,
        params=params,
    )
    return asyncio.run(pipeline.run(url))


def pos(res: RunResult) -> dict[str, int]:
    return {k: v for k, v in res.descartados_por_motivo.items() if k.startswith("pos:")}


@pytest.mark.parametrize("caso", ["aluguel_pagina_completa", "venda_pagina_completa"])
@pytest.mark.parametrize(
    ("param", "atributo", "minimo"),
    [("quartos_min", "quartos", 3), ("area_min_m2", "area_m2", 60.0), ("vagas_min", "vagas", 2)],
)
def test_minimo_sobre_a_pagina_completa(
    caso: str, param: str, atributo: str, minimo: float
) -> None:
    todos = rodar(caso).itens
    esperados = [
        i["codigo_na_fonte"]
        for i in todos
        if i["atributos"].get(atributo) is not None and i["atributos"][atributo] >= minimo
    ]
    sem = sum(i["atributos"].get(atributo) is None for i in todos)
    res = rodar(caso, {param: minimo})
    assert [i["codigo_na_fonte"] for i in res.itens] == esperados
    assert 0 < len(esperados) < len(todos)
    nome = atributo.removesuffix("_m2")
    esperado_pos = {f"pos:{nome}_abaixo_do_minimo": len(todos) - len(esperados) - sem}
    if sem:
        esperado_pos[f"pos:sem_{nome}"] = sem
    assert pos(res) == esperado_pos
    assert res.outcome == "ok"


def test_filtros_combinados_sobre_a_pagina_de_aluguel() -> None:
    params = valida_params(
        ParamsImoveis,
        {
            "finalidade": "aluguel",
            "cidades": [{"uf": "sp", "nome": "sao paulo"}],
            "quartos_min": 2,
            "area_min_m2": 50,
            "vagas_min": 1,
        },
    )
    res = rodar("aluguel_pagina_completa", params)
    assert res.itens
    for i in res.itens:
        a = i["atributos"]
        assert i["finalidade"] == "aluguel" and i["cidade"] == "São Paulo"
        assert a["quartos"] >= 2 and a["area_m2"] >= 50 and a["vagas"] >= 1
    assert len(res.itens) + sum(pos(res).values()) == 50
    assert res.erros_schema == {}


def test_minimo_que_descarta_tudo_e_zero_legitimo() -> None:
    """D59: zero itens só por filtro da vertical é ``ok_empty_filtered``."""
    res = rodar("venda_pagina_completa", {"quartos_min": 50})
    assert (res.itens, res.outcome) == ([], "ok_empty_filtered")


# ---------------------------------------------------------------- paginação (D81, D82)


class RelogioFalso:
    """Avança o tempo em ``dormir`` sem esperar de verdade."""

    def __init__(self) -> None:
        self.t = T0
        self.dormidas: list[float] = []

    def agora(self) -> float:
        return self.t

    async def dormir(self, segundos: float) -> None:
        self.dormidas.append(segundos)
        self.t += max(0.0, segundos)


def acolchoa(caso: str) -> bytes:
    """Corpo da fixture completado até ``min_bytes`` da spec com um comentário HTML."""
    corpo = (FIXTURES / caso / "page.html").read_bytes()
    falta = SPEC.fetch.guards.min_bytes - len(corpo)
    return (
        corpo
        + b"<!-- enchimento de teste: min_bytes da spec (D76) "
        + b"." * max(0, falta)
        + b" -->"
    )


_PAGE_INDEX = re.compile(rb'pageIndex\\":\d+')


def servida(caso: str, url: str) -> bytes:
    """Corpo acolchoado; nas fixtures do primeiro lote, ``pageIndex`` = página pedida (D91)."""
    corpo = acolchoa(caso)
    meta = json.loads((FIXTURES / caso / "page.meta.json").read_text(encoding="utf-8"))
    if "pagina_pedida" in meta:
        return corpo
    assert SPEC.pagination is not None
    pedido = parse_qs(urlsplit(url).query).get(SPEC.pagination.param, [str(SPEC.pagination.start)])
    novo = b'pageIndex\\":' + pedido[0].encode()
    corpo, n = _PAGE_INDEX.subn(novo, corpo)
    assert n == 1, caso
    return corpo


def rodar_busca(
    params: dict[str, Any],
    paginas: dict[str, str],
    max_pages: int | None = None,
    cru: bool = False,
    *,
    montadas: list[BuscaMontada] | None = None,
    filtra_cidades: bool = False,
) -> tuple[RunResult, FakeFetcher, RelogioFalso]:
    """``paginas``: URL -> caso de fixture. URL fora do mapa responde 404.

    As buscas saem de ``params`` (com ``cidades``, D121) ou de ``montadas``, quando dadas (as
    fixtures do lote de 2026-12-10 são de buscas por UF, e o ``canonicalUrl`` delas só confere
    com aquela URL, D90). Sem ``filtra_cidades``, o ``Pipeline`` recebe os validados sem
    ``cidades``: o assunto é a paginação, e o filtro de cidade tem testes próprios.
    """
    validados, de_params = prepara_buscas(SPEC, params, scraper_imoveis.VERTICAL)
    if montadas is None:
        montadas = de_params
    sem_cidades = {k: v for k, v in validados.items() if filtra_cidades or k != "cidades"}
    corpos = {
        u: (FIXTURES / c / "page.html").read_bytes() if cru else servida(c, u)
        for u, c in paginas.items()
    }
    fetcher = FakeFetcher(corpos)
    relogio = RelogioFalso()
    guard = Guard(SPEC, fetcher, relogio=relogio, rng=random.Random(1))  # noqa: S311
    pipeline = Pipeline(
        SPEC,
        FakeFetcher({}),
        lambda: RELOGIO,
        posprocessadores=POSPROCESSADORES,
        vertical=VERTICAL,
        params=sem_cidades,
        guard=guard,
    )
    res = asyncio.run(pipeline.run_buscas(montadas, max_pages))
    return res, fetcher, relogio


ALUGUEL = f"{OLX}/aluguel/estado-sp/sao-paulo"
APTO = f"{OLX}/aluguel/apartamentos/estado-sp/sao-paulo"
CASA = f"{OLX}/aluguel/casas/estado-sp/sao-paulo"


def busca_do_meta(caso: str) -> BuscaMontada:
    """A busca que pediu a fixture do lote de 2026-12-10, pela URL do meta (busca por UF)."""
    meta = json.loads((FIXTURES / caso / "page.meta.json").read_text(encoding="utf-8"))
    url = "https://www.olx.com.br" + meta["parametros_busca"]["caminho"]
    return BuscaMontada(url=url, pagination=SPEC.pagination)


def test_sem_enchimento_o_guarda_de_min_bytes_recusa() -> None:
    res, fetcher, _ = rodar_busca(
        {"finalidade": "aluguel", "cidades": SP}, {ALUGUEL: "aluguel_pagina_completa"}, cru=True
    )
    assert res.itens == []
    assert res.paginas[0].tipo == "payload_missing"
    assert fetcher.calls[0] == ALUGUEL


def test_pagina_para_em_max_pages_com_total_grande() -> None:
    """Página 1 declara 358130 anúncios (7163 páginas de 50): a busca para no teto (2, D121
    item 4) e a página 3 nunca é pedida."""
    paginas = {
        ALUGUEL: "aluguel_pagina_completa",
        f"{ALUGUEL}?o=2": "preco_anterior",
        f"{ALUGUEL}?o=3": "destaque",
    }
    res, fetcher, relogio = rodar_busca({"finalidade": "aluguel", "cidades": SP}, paginas)
    assert fetcher.calls == [ALUGUEL, f"{ALUGUEL}?o=2"]
    assert (res.outcome, res.stop_reason) == ("ok", "max_pages")
    assert [b.como_dict()["stop_reason"] for b in res.buscas] == ["max_pages"]
    # página 2 (preco_anterior): 4 aluguéis e 4 vendas; as 4 vendas caem no filtro.
    assert res.descartados_por_motivo["pos:finalidade_diferente"] == 4
    assert res.duplicados == 0
    ids = [i["codigo_na_fonte"] for i in res.itens]
    assert len(ids) == len(set(ids)) == 50 + 4
    assert all(i["finalidade"] == "aluguel" for i in res.itens)
    assert all(d >= SPEC.fetch.rate_limit.min_delay_s for d in relogio.dormidas)


def test_max_pages_do_cli_sobrescreve_a_spec() -> None:
    paginas = {ALUGUEL: "aluguel_pagina_completa", f"{ALUGUEL}?o=2": "venda_pagina_completa"}
    res, fetcher, _ = rodar_busca({"finalidade": "aluguel", "cidades": SP}, paginas, max_pages=1)
    assert fetcher.calls == [ALUGUEL]
    assert res.stop_reason == "max_pages"


def test_para_na_ultima_pagina_pelo_total() -> None:
    """``anuncio_ressuscitado`` declara totalOfAds 8 e pageSize 50: só há uma página."""
    res, fetcher, _ = rodar_busca(
        {"finalidade": "aluguel", "cidades": SP, "tipos": ["apartamento"]},
        {APTO: "anuncio_ressuscitado", f"{APTO}?o=2": "aluguel_pagina_completa"},
    )
    assert fetcher.calls == [APTO]
    assert (res.outcome, res.stop_reason) == ("ok", "completed")
    assert res.buscas[0].como_dict()["paginas"] == 1


def test_pagina_so_com_ids_vistos_encerra_com_pagination_ignored() -> None:
    """D82: ``slot_sem_listid`` (ids 1 a 5) como página 2 repete a página 1 (ids 1 a 50)."""
    paginas = {
        ALUGUEL: "aluguel_pagina_completa",
        f"{ALUGUEL}?o=2": "slot_sem_listid",
        f"{ALUGUEL}?o=3": "venda_pagina_completa",
    }
    res, fetcher, _ = rodar_busca({"finalidade": "aluguel", "cidades": SP}, paginas)
    assert fetcher.calls == [ALUGUEL, f"{ALUGUEL}?o=2"]
    assert res.avisos == {"pagination_ignored": 1}
    assert (res.outcome, res.stop_reason, res.duplicados) == ("ok", "completed", 5)
    assert len(res.itens) == 50


def test_uma_busca_por_tipo_e_falha_de_pagina_encerra_so_a_sua_busca() -> None:
    """D80: a página 2 de apartamentos falha (404); a busca de casas continua."""
    paginas = {
        APTO: "aluguel_pagina_completa",
        CASA: "destaque_fixo_no_topo",  # ids 1 a 5, já vistos na busca de apartamentos
    }
    res, fetcher, _ = rodar_busca(
        {"finalidade": "aluguel", "cidades": SP, "tipos": ["apartamento", "casa"]}, paginas
    )
    assert fetcher.calls == [APTO, f"{APTO}?o=2", CASA]
    assert [b.como_dict()["stop_reason"] for b in res.buscas] == ["error", "completed"]
    assert (res.outcome, res.stop_reason) == ("partial", "error")
    assert res.duplicados == 5
    # D85: o filtro de tipo depois da extração tira o único item da página completa de aluguel
    # que não traz `real_estate_type` (sem tipo, como sem cidade na D50).
    assert res.descartados_por_motivo.get("pos:sem_tipo") == 1
    assert len(res.itens) == 49


def test_buscas_com_o_mesmo_conjunto_geram_identical_result_set() -> None:
    paginas = {APTO: "slot_sem_listid", CASA: "destaque_fixo_no_topo"}  # mesmos ids 1 a 5
    res, _, _ = rodar_busca(
        {"finalidade": "aluguel", "cidades": SP, "tipos": ["apartamento", "casa"]}, paginas
    )
    assert res.avisos == {"identical_result_set": 1}
    assert (res.outcome, len(res.itens), res.duplicados) == ("ok", 5, 5)


# ---------------------------------------------------------------- verificação de 2026-12-10


def test_spec_da_olx_declara_exclusao_canonico_e_indice() -> None:
    """D87, D90, D91: a spec da OLX usa os mecanismos genéricos do engine."""
    ext = SPEC.extract
    assert [r.motivo for r in ext.exclude] == ["lancamento_injetado"]
    quando = ext.exclude[0].quando
    assert (quando.from_, quando.name_key, quando.value_key, quando.name) == (
        "properties",
        "name",
        "value",
        "property_developer_name",
    )
    assert quando.operador() == ("exists", True)
    assert (ext.canonical_key, ext.page_index_key) == ("canonicalUrl", "pageIndex")


def test_busca_de_aluguel_nao_traz_os_lancamentos_injetados() -> None:
    """D87: na página real com os 7 injetados, a busca devolve só os 43 aluguéis."""
    busca = busca_do_meta("lancamento_injetado_aluguel")
    res, fetcher, _ = rodar_busca(
        {"finalidade": "aluguel", "cidades": SP, "tipos": ["apartamento"]},
        {busca.url: "lancamento_injetado_aluguel"},
        max_pages=1,
        montadas=[busca],
    )
    assert fetcher.calls == [busca.url]  # canonicalUrl e pageIndex coerentes com o pedido
    assert (res.outcome, res.erros, res.avisos) == ("ok", [], {})
    assert res.descartados_por_motivo == {"sem:listId": 7, "exclude:lancamento_injetado": 7}
    assert len(res.itens) == 43
    assert {i["finalidade"] for i in res.itens} == {"aluguel"}
    assert max(i["preco_aluguel_cent"] for i in res.itens) < 289_880_00


def test_pagina_de_outra_busca_e_unexpected_redirect() -> None:
    """D90: a página de apartamentos servida no lugar de casas nunca vira resultado."""
    res, _, _ = rodar_busca(
        {"finalidade": "aluguel", "cidades": SP, "tipos": ["casa"]},
        {CASA: "lancamento_injetado_aluguel"},
    )
    assert res.itens == []
    assert [p.tipo for p in res.paginas] == ["unexpected_redirect"]
    assert res.falhas_por_tipo == {"unexpected_redirect": 1}
    assert res.outcome == "failed"


def test_teto_de_pagina_encerra_a_busca_sem_aproveitar_a_pagina() -> None:
    """D91: a página 2 servida com ``pageIndex`` 100 encerra a busca, sem erro."""
    por_uf = f"{OLX}/aluguel/estado-sp"  # a busca do meta de teto_de_pagina (canonicalUrl, D90)
    res, fetcher, _ = rodar_busca(
        {"finalidade": "aluguel", "cidades": SP},
        {por_uf: "aluguel_pagina_completa", f"{por_uf}?o=2": "teto_de_pagina"},
        montadas=[BuscaMontada(url=por_uf, pagination=SPEC.pagination)],
    )
    assert fetcher.calls == [por_uf, f"{por_uf}?o=2"]
    assert res.avisos == {"pagina_diferente_da_pedida": 1}
    assert (res.outcome, res.stop_reason, res.erros) == ("ok", "completed", [])
    assert len(res.itens) == 50  # só os da página 1


def test_spec_da_olx_da_caminho_proprio_so_ao_terreno() -> None:
    """D94: só terreno tem caminho próprio; os demais tipos seguem ``path``."""
    assert SPEC.search is not None
    assert SPEC.search.caminhos_alternativos() == {
        "terreno": ["terrenos", "estado-{uf}", "{cidade}"]
    }
    assert "terreno" not in SPEC.search.maps["tipos"]


def test_busca_de_terreno_por_params_sai_como_venda() -> None:
    """D92 + D94: a busca de terreno monta /imoveis/terrenos/estado-sp/sao-paulo e os itens
    saem como venda; a fixture (busca por UF) roda na URL do meta, e o canonicalUrl dela
    confere com o caminho pedido (D90)."""
    params = {"finalidade": "venda", "cidades": SP, "tipos": ["terreno"]}
    assert urls(**params) == [f"{OLX}/terrenos/estado-sp/sao-paulo"]
    busca = busca_do_meta("terrenos_pagina_completa")
    res, fetcher, _ = rodar_busca(
        params, {busca.url: "terrenos_pagina_completa"}, max_pages=1, montadas=[busca]
    )
    assert fetcher.calls == [busca.url]
    assert (res.outcome, res.erros) == ("ok", [])
    assert len(res.itens) == 43
    assert {(i["finalidade"], i["atributos"]["tipo_imovel"]) for i in res.itens} == {
        ("venda", "terreno")
    }


# ---------------------------------------------------------------- verificação de 2026-12-12 (D121)

PARAISOPOLIS = f"{OLX}/venda/casas/estado-mg/paraisopolis"
SAO_BENTO = f"{OLX}/venda/casas/estado-sp/sao-bento-do-sapucai"


def test_spec_da_olx_declara_a_marca_de_expansao() -> None:
    """D121 item 3: a chave do payload que marca a expansão da região."""
    assert SPEC.extract.expansion_key == "expansionLoc"


def test_pagina_com_expansao_e_a_ultima_da_busca() -> None:
    """D121 item 3: a página 1 de Paraisópolis traz ``expansionLoc`` (22 itens da cidade e 28
    de cidades próximas): a página 2 não é pedida e os itens de outras cidades saem pelo filtro
    de cidade (D120 item 2)."""
    res, fetcher, _ = rodar_busca(
        {
            "finalidade": "venda",
            "tipos": ["casa"],
            "cidades": [{"uf": "MG", "nome": "Paraisópolis"}],
        },
        {PARAISOPOLIS: "cidade_com_expansao", f"{PARAISOPOLIS}?o=2": "cidade_sem_expansao"},
        filtra_cidades=True,
    )
    assert fetcher.calls == [PARAISOPOLIS]
    assert (res.outcome, res.stop_reason, res.erros) == ("ok", "completed", [])
    assert [b.como_dict()["stop_reason"] for b in res.buscas] == ["completed"]
    assert res.descartados_por_motivo["pos:cidade_diferente"] == 28
    assert res.itens
    assert {(i["uf"], i["cidade"]) for i in res.itens} == {("MG", "Paraisópolis")}


def test_pagina_sem_expansao_segue_para_a_pagina_2() -> None:
    """Contraste (D121 itens 3 e 4): sem a marca, a busca de São Bento do Sapucaí (105
    anúncios) pede a página 2 e para no teto de 2 páginas."""
    res, fetcher, _ = rodar_busca(
        {
            "finalidade": "venda",
            "tipos": ["casa"],
            "cidades": [{"uf": "SP", "nome": "São Bento do Sapucaí"}],
        },
        {SAO_BENTO: "cidade_sem_expansao", f"{SAO_BENTO}?o=2": "slot_sem_listid"},
        filtra_cidades=True,
    )
    assert fetcher.calls == [SAO_BENTO, f"{SAO_BENTO}?o=2"]
    assert res.stop_reason == "max_pages"
    assert {(i["uf"], i["cidade"]) for i in res.itens} == {("SP", "São Bento do Sapucaí")}


def test_cidade_redirecionada_descarta_a_busca_e_o_erro_cita_a_url() -> None:
    """D121 item 6, D90: a OLX não reconhece a cidade e serve a categoria no Brasil inteiro
    (aqui, a fixture do fallback com ``canonicalUrl`` ``/imoveis/aluguel``). A busca dessa
    cidade é descartada, o erro cita a URL pedida (que traz a cidade) e a execução é parcial;
    a busca da outra cidade segue."""
    res, fetcher, _ = rodar_busca(
        {
            "finalidade": "venda",
            "tipos": ["casa"],
            "cidades": [
                {"uf": "MG", "nome": "Paraisópolis"},
                {"uf": "SP", "nome": "São Bento do Sapucaí"},
            ],
        },
        {PARAISOPOLIS: "fallback_slug_inexistente", SAO_BENTO: "cidade_sem_expansao"},
        max_pages=1,
        filtra_cidades=True,
    )
    assert fetcher.calls == [PARAISOPOLIS, SAO_BENTO]
    assert [p.tipo for p in res.paginas] == ["unexpected_redirect", "ok"]
    assert (res.outcome, res.stop_reason) == ("partial", "error")
    assert len(res.erros) == 1
    assert res.erros[0].startswith(f"{PARAISOPOLIS}: ")
    assert "/imoveis/aluguel" in res.erros[0]
    assert {i["cidade"] for i in res.itens} == {"São Bento do Sapucaí"}
