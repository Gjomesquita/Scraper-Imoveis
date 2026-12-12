"""S5b no engine: bloco ``search`` e modelo de parâmetros (D78), buscas da run (D80),
paginação (D81), identidade e páginas repetidas (D82), ``--debug-html`` (D84) e o aviso de
orçamento na carga (S2, 4.4). Sem rede: fetcher roteirizado e relógio falso."""

from __future__ import annotations

import io
import json
import random
import sys
from importlib.metadata import EntryPoint
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import pytest
import yaml
from pydantic import BaseModel
from scraper_engine import (
    GRUPO_VERTICAIS,
    ParamsError,
    Pipeline,
    VerticalRegistrada,
    descobrir_vertical,
    monta_buscas,
    prepara_buscas,
    requisicoes_previstas,
    valida_params,
)
from scraper_engine.busca import BuscaMontada, orcamento_apertado
from scraper_engine.cli import main, pasta_ignorada_pelo_git
from scraper_engine.errors import SpecError
from scraper_engine.fetch.base import FakeFetcher, FetchResult
from scraper_engine.fetch.guard import Guard
from scraper_engine.result import RunResult
from scraper_engine.spec import parse_spec
from scraper_engine.spec.models import PaginationSpec, SourceSpec

TOY = Path(__file__).parent / "fixtures" / "toy"
SPEC = TOY / "livros.yaml"
BASE = "https://livraria.example/livros"
FIC = f"{BASE}/generos/ficcao"
BRO = f"{FIC}/brochura"
DURA = f"{FIC}/capa-dura"
T0 = 1_800_000_000.0

BLOCOS: dict[str, Any] = {
    "search": {
        "path": ["{genero}", "{formatos}"],
        "maps": {
            "genero": {"ficcao": "generos/ficcao", "tecnico": "generos/tecnico"},
            "formatos": {"brochura": "brochura", "capa_dura": "capa-dura"},
        },
        "expand": "formatos",
        "query": {
            "pmin": {"param": "preco_min_cent", "convert": "cents_to_units_floor"},
            "pmax": {"param": "preco_max_cent", "convert": "cents_to_units_ceil"},
        },
    },
    "pagination": {"param": "p", "start": 1, "max_pages": 3},
    "identity": "id",
}


class RelogioFalso:
    def __init__(self, t: float = T0) -> None:
        self.t = t
        self.dormidas: list[float] = []

    def agora(self) -> float:
        return self.t

    async def dormir(self, segundos: float) -> None:
        self.dormidas.append(segundos)
        self.t += max(0.0, segundos)


class Roteiro:
    """URL -> resposta; URL desconhecida responde 404. Guarda as URLs pedidas."""

    def __init__(self, respostas: dict[str, FetchResult]) -> None:
        self.respostas = respostas
        self.urls: list[str] = []

    async def fetch(self, url: str) -> FetchResult:
        self.urls.append(url)
        return self.respostas.get(url) or FetchResult(url=url, status=404, body=b"")


def html_rsc(payload: Any) -> str:
    return f"<script>self.__next_f.push([1,{json.dumps(json.dumps(payload))}])</script>"


def pagina(url: str, ids: list[int], total: int | None = 99, por_pagina: int = 2) -> FetchResult:
    page: dict[str, Any] = {
        "perPage": por_pagina,
        "books": [{"bookId": i, "title": f"Livro {i}", "price": "R$ 10,00"} for i in ids],
    }
    if total is not None:
        page["totalBooks"] = total
    corpo = html_rsc({"page": page}).encode("utf-8")
    return FetchResult(url=url, status=200, body=corpo, url_final=url, duracao_s=0.2)


def dados_spec(**mudancas: Any) -> dict[str, Any]:
    dados: dict[str, Any] = yaml.safe_load(SPEC.read_text(encoding="utf-8"))
    dados["robots_policy"] = "ignore"
    dados.update(json.loads(json.dumps(BLOCOS)))
    dados.update(mudancas)
    return dados


def spec_busca(**mudancas: Any) -> SourceSpec:
    return parse_spec(dados_spec(**mudancas))


def iso() -> Any:
    from datetime import UTC, datetime

    return datetime(2026, 12, 7, 12, 0, 0, tzinfo=UTC)


async def roda(
    params: dict[str, Any],
    respostas: dict[str, FetchResult],
    *,
    spec: SourceSpec | None = None,
    max_pages: int | None = None,
    debug_html: Path | None = None,
) -> tuple[RunResult, Roteiro]:
    spec = spec or spec_busca()
    rot = Roteiro(respostas)
    guard = Guard(spec, rot, relogio=RelogioFalso(), rng=random.Random(1))  # noqa: S311
    pipe = Pipeline(spec, FakeFetcher({}), iso, guard=guard, params=params, debug_html=debug_html)
    res = await pipe.run_buscas(monta_buscas(spec, params), max_pages)
    return res, rot


def p(url: str, n: int) -> str:
    return url if n == 1 else f"{url}?p={n}"


# ---------------------------------------------------------------- spec (D78, D81, D82)


def test_spec_com_blocos_de_busca() -> None:
    spec = spec_busca()
    assert spec.search is not None and spec.search.expand == "formatos"
    assert spec.pagination == PaginationSpec(param="p", start=1, max_pages=3)
    assert spec.identity == "id"
    assert PaginationSpec(param="o").max_pages == 3  # padrão da D81


@pytest.mark.parametrize(
    ("mudancas", "trecho"),
    [
        ({"identity": "nao_existe"}, "identity"),
        ({"search": None}, "pagination exige"),
        ({"search": {"path": ["x"], "maps": {"genero": {}}}}, "maps de parâmetros fora"),
        ({"search": {"path": ["{genero}"], "expand": "formatos"}}, "expand"),
        ({"search": {"path": ["{genero"]}}, "malformado"),
        (
            {"search": {"path": [], "query": {"p": {"param": "x"}}}},
            "parâmetro de página",
        ),
        ({"search": {"path": [], "query": {"q": {"param": "x", "convert": "y"}}}}, "convert"),
        ({"pagination": {"param": "p", "max_pages": 0}}, "max_pages"),
        ({"base_url": None}, "base_url"),
    ],
)
def test_spec_de_busca_invalida(mudancas: dict[str, Any], trecho: str) -> None:
    with pytest.raises(SpecError, match=trecho):
        spec_busca(**mudancas)


# ---------------------------------------------------------------- montagem das URLs (D78, D80)


def test_uma_busca_por_elemento_do_expand_com_mapas_e_conversoes() -> None:
    params = {
        "genero": "ficcao",
        "formatos": ["brochura", "capa_dura", "brochura"],
        "preco_min_cent": 1050,
        "preco_max_cent": 4901,
    }
    buscas = monta_buscas(spec_busca(), params)
    assert [b.url for b in buscas] == [f"{BRO}?pmin=10&pmax=50", f"{DURA}?pmin=10&pmax=50"]
    assert buscas[0].url_da_pagina(1) == f"{BRO}?pmin=10&pmax=50"
    assert buscas[0].url_da_pagina(3) == f"{BRO}?pmin=10&pmax=50&p=3"


def test_sem_elementos_no_expand_uma_busca_sem_o_segmento() -> None:
    for params in ({"genero": "ficcao"}, {"genero": "ficcao", "formatos": []}):
        assert [b.url for b in monta_buscas(spec_busca(), params)] == [FIC]


def test_valor_sem_mapa_entra_escapado() -> None:
    spec = spec_busca(search={"path": ["autor-{autor}"]}, pagination=None)
    assert monta_buscas(spec, {"autor": "Ana Maria/2"})[0].url == f"{BASE}/autor-Ana%20Maria%2F2"


@pytest.mark.parametrize(
    ("params", "trecho"),
    [
        ({"genero": "ficcao", "formatos": ["ebook"]}, "'ebook' de 'formatos' não tem caminho"),
        ({"genero": "poesia"}, "aceitos: ficcao, tecnico"),
        ({"genero": ["ficcao"]}, "só o parâmetro de expand"),
        ({"genero": "ficcao", "formatos": "brochura"}, "deve ser uma lista"),
        ({"genero": "ficcao", "preco_min_cent": "10"}, "exige inteiro"),
    ],
)
def test_parametros_sem_url_possivel_sao_params_error(params: dict[str, Any], trecho: str) -> None:
    with pytest.raises(ParamsError, match=trecho):
        monta_buscas(spec_busca(), params)


def test_spec_sem_search_e_params_error() -> None:
    dados = dados_spec()
    for chave in ("search", "pagination", "identity"):
        dados.pop(chave)
    with pytest.raises(ParamsError, match="search"):
        monta_buscas(parse_spec(dados), {"genero": "ficcao"})


# ---------------------------------------------------------------- caminho próprio por valor (D94)

#: ``digital`` vai para ``/ebooks/{genero}`` (com ``maps.genero``), sem o segmento do formato;
#: ``capa_dura`` tem caminho próprio que ainda usa ``maps.formatos``.
EXPAND_PATHS: dict[str, Any] = {
    "formatos": {
        "digital": ["ebooks", "{genero}"],
        "capa_dura": ["especiais", "{formatos}"],
    }
}
EBOOKS = f"{BASE}/ebooks/generos/ficcao"


def spec_com_caminhos(**search: Any) -> SourceSpec:
    bloco = {**json.loads(json.dumps(BLOCOS["search"])), "expand_paths": EXPAND_PATHS, **search}
    return spec_busca(search=bloco)


def test_valor_com_caminho_proprio_usa_a_lista_dele() -> None:
    params = {"genero": "ficcao", "formatos": ["digital"], "preco_max_cent": 990}
    buscas = monta_buscas(spec_com_caminhos(), params)
    assert [b.url for b in buscas] == [f"{EBOOKS}?pmax=10"]
    assert buscas[0].url_da_pagina(2) == f"{EBOOKS}?pmax=10&p=2"


def test_caminho_proprio_e_path_numa_busca_por_valor() -> None:
    """D80 + D94: uma busca por valor, cada uma no seu caminho, na ordem pedida."""
    params = {"genero": "ficcao", "formatos": ["brochura", "digital", "capa_dura", "digital"]}
    assert [b.url for b in monta_buscas(spec_com_caminhos(), params)] == [
        BRO,
        EBOOKS,
        f"{BASE}/especiais/capa-dura",
    ]


def test_sem_expand_o_caminho_padrao_continua() -> None:
    assert [b.url for b in monta_buscas(spec_com_caminhos(), {"genero": "ficcao"})] == [FIC]


def test_caminho_proprio_segue_as_regras_de_path() -> None:
    """Mesmos marcadores e regras: segmento sem valor é omitido; valor fora do mapa é erro."""
    spec = spec_com_caminhos()
    assert monta_buscas(spec, {"formatos": ["digital"]})[0].url == f"{BASE}/ebooks"
    with pytest.raises(ParamsError, match="'ebook' de 'formatos' não tem caminho"):
        monta_buscas(spec, {"genero": "ficcao", "formatos": ["digital", "ebook"]})


def test_maps_citado_so_no_caminho_proprio_e_aceito() -> None:
    spec = spec_com_caminhos(
        path=["{formatos}"],
        maps={
            "formatos": {"brochura": "brochura", "capa_dura": "capa-dura"},
            "genero": {"ficcao": "ficcao-e-fantasia"},
        },
        expand_paths={"formatos": {"digital": ["ebooks", "{genero}"]}},
    )
    params = {"genero": "ficcao", "formatos": ["digital"]}
    assert [b.url for b in monta_buscas(spec, params)] == [f"{BASE}/ebooks/ficcao-e-fantasia"]


@pytest.mark.parametrize(
    ("search", "trecho"),
    [
        ({"expand_paths": {"genero": {"x": ["y"]}}}, "não são o de expand: genero"),
        ({"expand": None, "expand_paths": EXPAND_PATHS}, "não são o de expand: formatos"),
        (
            {"expand_paths": {"formatos": {"digital": ["{formatos}"]}}},
            "'digital' não está em maps.formatos",
        ),
        ({"expand_paths": {"formatos": {"digital": ["ebooks-{genero"]}}}, "malformado"),
        ({"expand_paths": {"formatos": {"digital": "ebooks"}}}, "list"),
    ],
)
def test_caminho_proprio_invalido_na_carga(search: dict[str, Any], trecho: str) -> None:
    with pytest.raises(SpecError, match=trecho):
        spec_com_caminhos(**search)


def test_expand_paths_com_lista_vazia_e_recusado() -> None:
    with pytest.raises(SpecError, match="lista de segmentos vazia"):
        spec_com_caminhos(expand_paths={"formatos": {"digital": []}})


# ---------------------------------------------------------------- expand com lista (D120)

#: Duas listas no ``expand``: formato e região; ``digital`` tem caminho próprio (D94).
BLOCO_PRODUTO: dict[str, Any] = {
    **BLOCOS["search"],
    "path": ["{genero}", "{formatos}", "r-{regioes}"],
    "expand": ["formatos", "regioes"],
    "expand_paths": {"formatos": {"digital": ["ebooks", "r-{regioes}"]}},
}


def spec_produto(**search: Any) -> SourceSpec:
    return spec_busca(search={**json.loads(json.dumps(BLOCO_PRODUTO)), **search})


def test_expand_com_lista_e_o_produto_na_ordem_dada() -> None:
    """D120 item 3: uma busca por combinação; o primeiro nome varia por último."""
    spec = spec_produto()
    assert spec.search is not None
    assert spec.search.nomes_expand() == ["formatos", "regioes"]
    params = {"genero": "ficcao", "formatos": ["brochura", "digital"], "regioes": ["sul", "norte"]}
    assert [b.url for b in monta_buscas(spec, params)] == [
        f"{BRO}/r-sul",
        f"{BRO}/r-norte",
        f"{BASE}/ebooks/r-sul",
        f"{BASE}/ebooks/r-norte",
    ]
    # Com a ordem trocada no expand, a região varia por último.
    trocada = spec_produto(expand=["regioes", "formatos"])
    assert [b.url for b in monta_buscas(trocada, params)] == [
        f"{BRO}/r-sul",
        f"{BASE}/ebooks/r-sul",
        f"{BRO}/r-norte",
        f"{BASE}/ebooks/r-norte",
    ]


def test_expand_com_lista_sem_repeticao_e_lista_vazia_nao_multiplica() -> None:
    spec = spec_produto()
    params = {"genero": "ficcao", "formatos": ["brochura", "brochura"], "regioes": ["sul", "sul"]}
    assert [b.url for b in monta_buscas(spec, params)] == [f"{BRO}/r-sul"]
    sem_formato = {"genero": "ficcao", "formatos": [], "regioes": ["sul", "norte"]}
    assert [b.url for b in monta_buscas(spec, sem_formato)] == [f"{FIC}/r-sul", f"{FIC}/r-norte"]
    assert [b.url for b in monta_buscas(spec, {"genero": "ficcao"})] == [FIC]
    with pytest.raises(ParamsError, match="'regioes' deve ser uma lista"):
        monta_buscas(spec, {"genero": "ficcao", "regioes": "sul"})


def test_expand_com_um_nome_na_lista_vale_o_mesmo_que_o_nome() -> None:
    params = {"genero": "ficcao", "formatos": ["brochura", "capa_dura"]}
    lista = spec_busca(search={**BLOCOS["search"], "expand": ["formatos"]})
    assert [b.url for b in monta_buscas(lista, params)] == [
        b.url for b in monta_buscas(spec_busca(), params)
    ]


@pytest.mark.parametrize(
    ("search", "trecho"),
    [
        (
            {"expand_paths": {"formatos": {"digital": ["ebooks"]}, "regioes": {"sul": ["sul"]}}},
            "no máximo um dos parâmetros de expand",
        ),
        ({"expand": []}, "expand com lista vazia"),
        ({"expand": ["formatos", "regioes", "formatos"]}, "repetido: formatos"),
        ({"expand": ["formatos", "regioes", "idioma"]}, "expand 'idioma' não aparece em path"),
        ({"expand": ["regioes"]}, "não são o de expand: formatos"),
    ],
)
def test_expand_com_lista_invalido_na_carga(search: dict[str, Any], trecho: str) -> None:
    with pytest.raises(SpecError, match=trecho):
        spec_produto(**search)


class ParamsDoProduto(BaseModel):
    genero: str
    formatos: list[str] = []
    cidades: list[dict[str, str]]


def _regioes(params: Any) -> dict[str, Any]:
    """``params_da_busca`` de brinquedo: deriva ``regioes`` de ``cidades`` e mexe na entrada."""
    regioes = list(dict.fromkeys(c["regiao"] for c in params["cidades"]))
    params["cidades"].append({"regiao": "intrusa"})  # não pode vazar para os validados
    return {**params, "regioes": regioes}


def test_params_da_busca_so_monta_as_urls(tmp_path: Path) -> None:
    """D120 item 3: aplicado depois da validação e antes de montar as buscas; os validados
    devolvidos (os que vão aos pós-processadores) não mudam."""
    vertical = VerticalRegistrada(
        vertical_yaml=tmp_path / "v.yaml", modelo_params=ParamsDoProduto, params_da_busca=_regioes
    )
    params = {
        "genero": "ficcao",
        "formatos": ["brochura"],
        "cidades": [{"regiao": "sul"}, {"regiao": "norte"}, {"regiao": "sul"}],
    }
    validados, buscas = prepara_buscas(spec_produto(), params, vertical)
    assert validados == valida_params(ParamsDoProduto, params)
    assert "regioes" not in validados
    assert [b.url for b in buscas] == [f"{BRO}/r-sul", f"{BRO}/r-norte"]
    # Sem o hook, as regiões não existem e a busca não multiplica.
    sem = VerticalRegistrada(vertical_yaml=tmp_path / "v.yaml", modelo_params=ParamsDoProduto)
    assert [b.url for b in prepara_buscas(spec_produto(), params, sem)[1]] == [BRO]


def test_params_da_busca_precisa_ser_funcao(tmp_path: Path) -> None:
    with pytest.raises(TypeError, match="params_da_busca"):
        VerticalRegistrada(vertical_yaml=tmp_path / "v.yaml", params_da_busca="x")  # type: ignore[arg-type]


def test_requisicoes_previstas_sao_buscas_vezes_paginas() -> None:
    """D81, D120 item 5: páginas da spec (3), ``max_pages`` dado, ou 1 sem paginação."""
    assert requisicoes_previstas(spec_busca(), 4) == 12
    assert requisicoes_previstas(spec_busca(), 4, max_pages=2) == 8
    assert requisicoes_previstas(spec_busca(pagination=None), 4) == 4


def spec_com_guardas(prefixos: list[str], **search: Any) -> SourceSpec:
    bloco = {**json.loads(json.dumps(BLOCOS["search"])), "expand_paths": EXPAND_PATHS, **search}
    fetch = {"guards": {"allowed_path_prefixes": prefixos}}
    return spec_busca(search=bloco, fetch=fetch)


def test_caminho_proprio_fora_dos_prefixos_e_recusado() -> None:
    # EXPAND_PATHS: digital -> /livros/ebooks/{genero}; capa_dura -> /livros/especiais/...
    with pytest.raises(SpecError, match="/livros/ebooks/"):
        spec_com_guardas(["/livros/generos/", "/livros/especiais/"])


def test_path_fora_dos_prefixos_e_recusado() -> None:
    with pytest.raises(SpecError, match="fora de fetch.guards.allowed_path_prefixes"):
        spec_com_guardas(
            ["/livros/ebooks/", "/livros/especiais/"], path=["fixo", "{genero}", "{formatos}"]
        )


def test_caminhos_dentro_dos_prefixos_sao_aceitos() -> None:
    spec = spec_com_guardas(
        ["/livros/ebooks/", "/livros/especiais/", "/livros/fixo/"], path=["fixo", "{formatos}"]
    )
    assert spec.search is not None
    assert spec.search.caminhos_literais(BASE) == [
        "/livros/fixo/",
        "/livros/ebooks/",
        "/livros/especiais/",
    ]


def test_sem_prefixos_declarados_nada_e_conferido() -> None:
    assert spec_com_guardas([], path=["fixo", "{formatos}"]) is not None


def test_caminho_que_comeca_por_marcador_nao_e_conferido() -> None:
    # path = ["{genero}", ...] e "{formatos}"-primeiro: nenhum início literal a conferir
    spec = spec_com_guardas(["/qualquer/"], expand_paths={"formatos": {"digital": ["{genero}"]}})
    assert spec.search is not None
    assert spec.search.caminhos_literais(BASE) == []


def test_buscas_com_caminho_proprio_ficam_nos_guardas_da_spec() -> None:
    """Nenhuma URL montada (com ou sem caminho próprio) sai dos hosts e prefixos da spec."""
    spec = spec_com_caminhos()
    spec.fetch.guards.allowed_path_prefixes = ["/livros/"]
    guard = Guard(spec, FakeFetcher({}))
    params = {"genero": "ficcao", "formatos": ["brochura", "digital", "capa_dura"]}
    urls = [b.url_da_pagina(n) for b in monta_buscas(spec, params) for n in (1, 2)]
    assert len(urls) == 6
    assert all(guard.aceita(u) for u in urls)
    prefixos = tuple(spec.fetch.guards.allowed_path_prefixes)
    assert all(urlsplit(u).path.startswith(prefixos) for u in urls)


def test_pagina_com_start_zero_e_consulta_existente() -> None:
    b = BuscaMontada(url=f"{BASE}?q=a", pagination=PaginationSpec(param="o", start=0))
    assert [b.url_da_pagina(n) for n in (1, 2, 3)] == [
        f"{BASE}?q=a",
        f"{BASE}?q=a&o=1",
        f"{BASE}?q=a&o=2",
    ]
    with pytest.raises(ValueError, match="página"):
        b.url_da_pagina(0)


def test_aviso_de_orcamento_acima_de_75_por_cento() -> None:
    spec = spec_busca()  # max_requests_per_run 12: limite 9
    assert not orcamento_apertado(spec, 3, 3)
    assert orcamento_apertado(spec, 2, 5)


# ---------------------------------------------------------------- modelo de parâmetros (D78)


def _toy(nome: str) -> VerticalRegistrada:
    sys.path.insert(0, str(TOY))
    try:
        ep = EntryPoint(name="livros", value="livros_brinquedo:VERTICAL", group=GRUPO_VERTICAIS)
        return descobrir_vertical(nome, [ep])
    finally:
        sys.path.remove(str(TOY))


def test_valida_params_devolve_json_sem_nulos() -> None:
    modelo = _toy("livros").modelo_params
    assert modelo is not None
    validado = valida_params(modelo, {"genero": "ficcao", "autor": None})
    assert validado == {"genero": "ficcao", "formatos": []}


def test_valida_params_invalido_e_params_error() -> None:
    modelo = _toy("livros").modelo_params
    assert modelo is not None
    with pytest.raises(ParamsError, match="genero"):
        valida_params(modelo, {"formatos": ["brochura"], "extra": 1})


def test_registro_recusa_modelo_que_nao_e_pydantic() -> None:
    with pytest.raises(TypeError, match="BaseModel"):
        VerticalRegistrada(vertical_yaml=TOY / "livros.vertical.yaml", modelo_params=dict)  # type: ignore[arg-type]

    class Ok(BaseModel):
        pass

    assert VerticalRegistrada(TOY / "livros.vertical.yaml", (), Ok).modelo_params is Ok


# ---------------------------------------------------------------- paginação (D81)


async def test_para_na_ultima_pagina_pelo_total() -> None:
    resp = {p(FIC, 1): pagina(FIC, [1, 2], total=5), p(FIC, 2): pagina(p(FIC, 2), [3, 4], total=5)}
    resp[p(FIC, 3)] = pagina(p(FIC, 3), [5], total=5)
    res, rot = await roda({"genero": "ficcao"}, resp, max_pages=10)
    assert rot.urls == [p(FIC, 1), p(FIC, 2), p(FIC, 3)]
    assert [i["id"] for i in res.itens] == ["1", "2", "3", "4", "5"]
    assert (res.outcome, res.stop_reason) == ("ok", "completed")
    assert [b.como_dict() for b in res.buscas] == [
        {"url": FIC, "paginas": 3, "itens": 5, "duplicados": 0, "stop_reason": "completed"}
    ]


@pytest.mark.parametrize(("teto", "esperado"), [(None, 3), (2, 2), (1, 1)])
async def test_para_em_max_pages(teto: int | None, esperado: int) -> None:
    resp = {p(FIC, n): pagina(p(FIC, n), [2 * n - 1, 2 * n]) for n in range(1, 6)}
    res, rot = await roda({"genero": "ficcao"}, resp, max_pages=teto)
    assert rot.urls == [p(FIC, n) for n in range(1, esperado + 1)]
    assert (res.outcome, res.stop_reason) == ("ok", "max_pages")
    assert res.buscas[0].stop_reason == "max_pages"


async def test_max_pages_na_ultima_pagina_pelo_total_e_completed() -> None:
    resp = {p(FIC, n): pagina(p(FIC, n), [2 * n - 1, 2 * n], total=4) for n in (1, 2)}
    res, _ = await roda({"genero": "ficcao"}, resp, max_pages=2)
    assert res.stop_reason == "completed"


async def test_pagina_vazia_no_fim_dos_resultados_encerra_sem_erro() -> None:
    # o total encolheu entre as páginas: a 2ª vem vazia declarando total 2 (S2, end_of_results)
    resp = {p(FIC, 1): pagina(FIC, [1, 2], total=10), p(FIC, 2): pagina(p(FIC, 2), [], total=2)}
    res, rot = await roda({"genero": "ficcao"}, resp)
    assert rot.urls == [p(FIC, 1), p(FIC, 2)]
    assert (res.outcome, res.stop_reason, res.erros) == ("ok", "completed", [])
    assert [pg.tipo for pg in res.paginas] == ["ok", "ok"]


async def test_pagina_vazia_com_total_maior_e_falha_que_encerra_a_busca() -> None:
    resp = {p(FIC, 1): pagina(FIC, [1, 2], total=10), p(FIC, 2): pagina(p(FIC, 2), [], total=10)}
    res, rot = await roda({"genero": "ficcao"}, resp)
    assert rot.urls == [p(FIC, 1), p(FIC, 2)]
    assert (res.outcome, res.stop_reason) == ("partial", "error")
    assert res.paginas[1].tipo == "layout_broken"
    assert res.buscas[0].stop_reason == "error"


async def test_falha_encerra_a_busca_e_as_outras_seguem() -> None:
    resp = {
        p(BRO, 1): pagina(BRO, [1, 2]),  # a página 2 de BRO não está no roteiro: 404
        p(DURA, 1): pagina(DURA, [7, 8], total=4),
        p(DURA, 2): pagina(p(DURA, 2), [9, 10], total=4),
    }
    res, rot = await roda({"genero": "ficcao", "formatos": ["brochura", "capa_dura"]}, resp)
    assert rot.urls == [p(BRO, 1), p(BRO, 2), p(DURA, 1), p(DURA, 2)]
    assert [b.stop_reason for b in res.buscas] == ["error", "completed"]
    assert (res.outcome, res.stop_reason) == ("partial", "error")
    assert [i["id"] for i in res.itens] == ["1", "2", "7", "8", "9", "10"]


async def test_orcamento_interrompe_a_run_inteira_e_avisa_na_carga() -> None:
    dados = dados_spec()
    dados["fetch"] = {"rate_limit": {"max_requests_per_run": 2}}
    spec = parse_spec(dados)
    resp = {
        p(u, n): pagina(p(u, n), [n * 10 + i for i in (1, 2)])
        for u in (BRO, DURA)
        for n in (1, 2, 3)
    }
    res, rot = await roda(
        {"genero": "ficcao", "formatos": ["brochura", "capa_dura"]}, resp, spec=spec
    )
    assert rot.urls == [p(BRO, 1), p(BRO, 2)]
    assert (res.outcome, res.stop_reason) == ("partial", "budget")
    assert [b.stop_reason for b in res.buscas] == ["budget"]
    assert res.avisos == {"budget_over_75pct": 1}


async def test_sem_aviso_de_orcamento_dentro_do_limite() -> None:
    resp = {p(FIC, 1): pagina(FIC, [1], total=1)}
    res, _ = await roda({"genero": "ficcao"}, resp)
    assert res.avisos == {}


# ---------------------------------------------------------------- identidade (D82)


async def test_janela_deslizante_descarta_repetidos() -> None:
    resp = {
        p(FIC, 1): pagina(FIC, [1, 2], total=6),
        p(FIC, 2): pagina(p(FIC, 2), [2, 3], total=6),
        p(FIC, 3): pagina(p(FIC, 3), [4, 5], total=6),
    }
    res, _ = await roda({"genero": "ficcao"}, resp)
    assert [i["id"] for i in res.itens] == ["1", "2", "3", "4", "5"]
    assert res.duplicados == 1
    assert [pg.duplicados for pg in res.paginas] == [0, 1, 0]
    assert [pg.itens for pg in res.paginas] == [2, 1, 2]
    assert res.buscas[0].duplicados == 1
    assert res.avisos == {}


async def test_pagina_so_com_ids_vistos_encerra_com_pagination_ignored() -> None:
    resp = {
        p(FIC, 1): pagina(FIC, [1, 2]),
        p(FIC, 2): pagina(p(FIC, 2), [2, 1]),
        p(FIC, 3): pagina(p(FIC, 3), [5, 6]),
    }
    res, rot = await roda({"genero": "ficcao"}, resp)
    assert rot.urls == [p(FIC, 1), p(FIC, 2)]
    assert res.avisos == {"pagination_ignored": 1}
    assert (res.outcome, res.stop_reason, res.duplicados) == ("ok", "completed", 2)


async def test_buscas_com_o_mesmo_conjunto_geram_identical_result_set() -> None:
    resp = {
        p(BRO, 1): pagina(BRO, [1, 2], total=2),
        p(DURA, 1): pagina(DURA, [2, 1], total=2),
    }
    res, _ = await roda({"genero": "ficcao", "formatos": ["brochura", "capa_dura"]}, resp)
    assert res.avisos == {"identical_result_set": 1}
    assert (res.outcome, len(res.itens), res.duplicados) == ("ok", 2, 2)
    assert [b.duplicados for b in res.buscas] == [0, 2]


async def test_identidade_tambem_vale_na_lista_de_urls() -> None:
    spec = spec_busca()
    rot = Roteiro({f"{BASE}?a": pagina(f"{BASE}?a", [1, 2]), f"{BASE}?b": pagina(f"{BASE}?b", [2])})
    guard = Guard(spec, rot, relogio=RelogioFalso(), rng=random.Random(1))  # noqa: S311
    res = await Pipeline(spec, FakeFetcher({}), iso, guard=guard).run([f"{BASE}?a", f"{BASE}?b"])
    assert (len(res.itens), res.duplicados, res.buscas) == (2, 1, [])


async def test_sem_identity_nada_e_deduplicado() -> None:
    dados = dados_spec()
    dados.pop("identity")
    resp = {p(FIC, 1): pagina(FIC, [1, 2], total=4), p(FIC, 2): pagina(p(FIC, 2), [2, 3], total=4)}
    res, _ = await roda({"genero": "ficcao"}, resp, spec=parse_spec(dados))
    assert (len(res.itens), res.duplicados, res.avisos) == (4, 0, {})


# ---------------------------------------------------------------- --debug-html no pipeline (D84)


def test_debug_html_grava_cada_pagina(tmp_path: Path) -> None:
    import asyncio

    resp = {p(FIC, 1): pagina(FIC, [1, 2], total=3), p(FIC, 2): pagina(p(FIC, 2), [3], total=3)}
    asyncio.run(roda({"genero": "ficcao"}, resp, debug_html=tmp_path))
    arquivos = sorted(x.name for x in tmp_path.iterdir())
    assert arquivos == ["pagina-001.html", "pagina-002.html"]
    assert (tmp_path / "pagina-002.html").read_bytes() == resp[p(FIC, 2)].body


# ---------------------------------------------------------------- CLI


class Ignorado:
    def __init__(self, resposta: bool | None) -> None:
        self.resposta = resposta
        self.pastas: list[Path] = []

    def __call__(self, pasta: Path) -> bool | None:
        self.pastas.append(pasta)
        return self.resposta


def _cli(
    tmp_path: Path,
    *args: str,
    respostas: dict[str, FetchResult] | None = None,
    dados: dict[str, Any] | None = None,
    ignorado: Ignorado | None = None,
) -> tuple[int, list[dict[str, Any]], list[dict[str, Any]], Roteiro]:
    arquivo = tmp_path / "livros_busca.yaml"
    arquivo.write_text(yaml.safe_dump(dados or dados_spec()), encoding="utf-8")
    out, err = io.BytesIO(), io.StringIO()
    rot = Roteiro(respostas or {})
    codigo = main(
        ["scrape", "--spec", str(arquivo), *args],
        stdout=out,
        stderr=err,
        stdin=io.StringIO(""),
        carregar_vertical=_toy,
        fetcher_http=rot,
        relogio=RelogioFalso(),
        rng=random.Random(1),  # noqa: S311
        verifica_ignorado=ignorado or Ignorado(True),
    )
    itens = [json.loads(x) for x in out.getvalue().decode("utf-8").splitlines()]
    return codigo, itens, [json.loads(x) for x in err.getvalue().splitlines()], rot


def _stats(err: list[dict[str, Any]]) -> dict[str, Any]:
    achados = [r for r in err if r.get("tipo") == "estatisticas"]
    assert len(achados) == 1
    return achados[0]


def _mensagens(err: list[dict[str, Any]], nivel: str | None = None) -> list[str]:
    return [
        r["mensagem"] for r in err if "mensagem" in r and (nivel is None or r["nivel"] == nivel)
    ]


def _paginas_fic(n: int, total: int = 99) -> dict[str, FetchResult]:
    return {p(FIC, k): pagina(p(FIC, k), [2 * k - 1, 2 * k], total=total) for k in range(1, n + 1)}


def test_cli_params_montam_as_buscas_e_paginam(tmp_path: Path) -> None:
    params = json.dumps({"genero": "ficcao", "autor": None})
    codigo, itens, err, rot = _cli(tmp_path, "--params", params, respostas=_paginas_fic(5))
    assert codigo == 0
    assert rot.urls == [p(FIC, 1), p(FIC, 2), p(FIC, 3)]
    assert len(itens) == 6
    st = _stats(err)
    assert (st["outcome"], st["stop_reason"], st["duplicados"]) == ("ok", "max_pages", 0)
    assert st["buscas"] == [
        {"url": FIC, "paginas": 3, "itens": 6, "duplicados": 0, "stop_reason": "max_pages"}
    ]
    assert all(pg["duplicados"] == 0 for pg in st["paginas"])


def test_cli_params_validados_vao_para_os_posprocessadores(tmp_path: Path) -> None:
    params = json.dumps({"genero": "ficcao", "autor": "Ninguém"})
    codigo, itens, err, _ = _cli(tmp_path, "--params", params, respostas=_paginas_fic(1, total=2))
    assert (codigo, itens, _stats(err)["outcome"]) == (0, [], "ok_empty_filtered")


def test_cli_max_pages_sobrescreve_a_spec(tmp_path: Path) -> None:
    params = '{"genero": "ficcao"}'
    _, _, err, rot = _cli(
        tmp_path, "--params", params, "--max-pages", "5", respostas=_paginas_fic(9)
    )
    assert len(rot.urls) == 5
    assert _stats(err)["avisos"] == {}  # 1 busca x 5 páginas <= 75% de 12


@pytest.mark.parametrize("valor", ["0", "-1", "x"])
def test_cli_max_pages_invalido_sai_2(tmp_path: Path, valor: str) -> None:
    codigo, _, err, rot = _cli(tmp_path, "--params", '{"genero": "ficcao"}', "--max-pages", valor)
    assert (codigo, rot.urls) == (2, [])
    assert any("--max-pages" in m for m in _mensagens(err))


def test_cli_aviso_de_orcamento_na_carga(tmp_path: Path) -> None:
    params = '{"genero": "ficcao", "formatos": ["brochura", "capa_dura"]}'
    respostas = {p(u, 1): pagina(u, [i, i + 1], total=2) for i, u in ((1, BRO), (3, DURA))}
    codigo, _, err, _ = _cli(tmp_path, "--params", params, "--max-pages", "5", respostas=respostas)
    assert codigo == 0
    assert _stats(err)["avisos"] == {"budget_over_75pct": 1}
    assert any("75%" in m for m in _mensagens(err, "WARNING"))


@pytest.mark.parametrize(
    ("params", "trecho"),
    [
        ('{"formatos": ["brochura"]}', "genero"),
        ('{"genero": "ficcao", "formatos": ["ebook"]}', "não tem caminho"),
        ('{"genero": "ficcao", "desconhecido": 1}', "desconhecido"),
    ],
)
def test_cli_params_invalidos_saem_2_sem_requisicao(
    tmp_path: Path, params: str, trecho: str
) -> None:
    codigo, itens, err, rot = _cli(tmp_path, "--params", params)
    assert (codigo, itens, rot.urls) == (2, [], [])
    assert any(trecho in m for m in _mensagens(err, "ERROR"))
    assert not any(r.get("tipo") == "estatisticas" for r in err)


def test_cli_sem_url_nem_params_sai_2(tmp_path: Path) -> None:
    codigo, _, err, _ = _cli(tmp_path)
    assert codigo == 2
    assert any("--url ou --params" in m for m in _mensagens(err))


def test_cli_spec_sem_search_com_params_sai_2(tmp_path: Path) -> None:
    dados = dados_spec()
    for chave in ("search", "pagination", "identity"):
        dados.pop(chave)
    codigo, _, err, _ = _cli(tmp_path, "--params", '{"genero": "ficcao"}', dados=dados)
    assert codigo == 2
    assert any("search" in m for m in _mensagens(err, "ERROR"))


def test_cli_busca_fora_dos_hosts_sai_2(tmp_path: Path) -> None:
    dados = dados_spec()
    dados["search"]["base_url"] = "https://outra.example/livros"
    codigo, _, _, rot = _cli(tmp_path, "--params", '{"genero": "ficcao"}', dados=dados)
    assert (codigo, rot.urls) == (2, [])


def test_cli_busca_file_nao_pagina_sai_2(tmp_path: Path) -> None:
    dados = dados_spec()
    dados["search"]["base_url"] = tmp_path.as_uri()
    codigo, _, err, _ = _cli(tmp_path, "--params", '{"genero": "ficcao"}', dados=dados)
    assert codigo == 2
    assert any("D68" in m for m in _mensagens(err, "ERROR"))


def test_cli_url_nao_pagina_e_ignora_max_pages(tmp_path: Path) -> None:
    respostas = _paginas_fic(3)
    codigo, itens, err, rot = _cli(tmp_path, "--url", FIC, "--max-pages", "3", respostas=respostas)
    assert (codigo, rot.urls, len(itens)) == (0, [FIC], 2)
    assert _stats(err)["buscas"] == []
    assert any("--max-pages ignorado" in m for m in _mensagens(err, "WARNING"))


def test_cli_url_com_params_nao_valida(tmp_path: Path) -> None:
    # D54/D80: com --url, --params só alimenta os pós-processadores, sem o modelo
    codigo, itens, _, _ = _cli(
        tmp_path, "--url", FIC, "--params", '{"autor": "Ninguém"}', respostas=_paginas_fic(1)
    )
    assert (codigo, itens) == (0, [])


def test_cli_bruto_monta_as_buscas_sem_validar(tmp_path: Path) -> None:
    params = '{"genero": "ficcao", "extra": 1}'
    codigo, itens, _, rot = _cli(
        tmp_path, "--bruto", "--params", params, respostas=_paginas_fic(1, 2)
    )
    assert (codigo, rot.urls, len(itens)) == (0, [FIC], 2)


@pytest.mark.parametrize(
    ("resposta", "nivel", "trecho"),
    [
        (False, "WARNING", "não está ignorada pelo git"),
        (None, "INFO", "não foi possível saber"),
    ],
)
def test_cli_debug_html_avisa_sobre_o_git(
    tmp_path: Path, resposta: bool | None, nivel: str, trecho: str
) -> None:
    pasta = tmp_path / "debug" / "html"
    ignorado = Ignorado(resposta)
    codigo, _, err, _ = _cli(
        tmp_path,
        "--params",
        '{"genero": "ficcao"}',
        "--debug-html",
        str(pasta),
        respostas=_paginas_fic(2, total=4),
        ignorado=ignorado,
    )
    assert codigo == 0
    assert ignorado.pastas == [pasta]
    assert sorted(x.name for x in pasta.iterdir()) == ["pagina-001.html", "pagina-002.html"]
    assert any(trecho in m for m in _mensagens(err, nivel))


def test_cli_debug_html_ignorada_nao_avisa(tmp_path: Path) -> None:
    pasta = tmp_path / "html"
    codigo, _, err, _ = _cli(
        tmp_path,
        "--params",
        '{"genero": "ficcao"}',
        "--debug-html",
        str(pasta),
        respostas=_paginas_fic(1, total=2),
    )
    assert codigo == 0
    assert not any("git" in m for m in _mensagens(err))
    assert [x.name for x in pasta.iterdir()] == ["pagina-001.html"]


def test_cli_debug_html_exige_pasta(tmp_path: Path) -> None:
    codigo, _, err, _ = _cli(tmp_path, "--params", '{"genero": "ficcao"}', "--debug-html")
    assert codigo == 2
    assert any("--debug-html" in m for m in _mensagens(err, "ERROR"))


def test_cli_debug_html_com_arquivo_no_lugar_da_pasta_sai_2(tmp_path: Path) -> None:
    arquivo = tmp_path / "ocupado"
    arquivo.write_text("x", encoding="utf-8")
    codigo, _, err, rot = _cli(
        tmp_path, "--params", '{"genero": "ficcao"}', "--debug-html", str(arquivo)
    )
    assert (codigo, rot.urls) == (2, [])
    assert any("--debug-html" in m for m in _mensagens(err, "ERROR"))


def test_pasta_ignorada_sem_git_instalado(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr("scraper_engine.cli.shutil.which", lambda _: None)
    assert pasta_ignorada_pelo_git(tmp_path) is None


def test_pasta_ignorada_pelo_codigo_do_git(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    import subprocess

    codigos = iter([0, 1, 128])

    def falso(*_: Any, **__: Any) -> subprocess.CompletedProcess[bytes]:
        return subprocess.CompletedProcess([], next(codigos), b"", b"")

    monkeypatch.setattr("scraper_engine.cli.shutil.which", lambda _: "git")
    monkeypatch.setattr("scraper_engine.cli.subprocess.run", falso)
    assert [pasta_ignorada_pelo_git(tmp_path) for _ in range(3)] == [True, False, None]
