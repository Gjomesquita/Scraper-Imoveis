"""D121 no engine: ``expand`` com lista de objetos (``search.expand_objects``, item 2) e parada
da paginação na marca de expansão (``extract.expansion_key``, item 3). Sem rede: HTML
sintético, fetcher roteirizado e relógio falso, na vertical de brinquedo (livros)."""

from __future__ import annotations

import json
import random
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
import yaml
from scraper_engine import ParamsError, Pipeline, monta_buscas
from scraper_engine.errors import SpecError
from scraper_engine.extract import extract_rsc_json
from scraper_engine.fetch.base import FakeFetcher, FetchResult
from scraper_engine.fetch.guard import Guard
from scraper_engine.result import RunResult
from scraper_engine.spec import parse_spec
from scraper_engine.spec.models import SourceSpec

TOY = Path(__file__).parent / "fixtures" / "toy"
SPEC = TOY / "livros.yaml"
BASE = "https://livraria.example/livros"
FIC = f"{BASE}/generos/ficcao"
T0 = 1_800_000_000.0

#: Uma busca por formato e ponto de venda; cada ponto é um objeto ``{regiao, loja}`` cujas
#: chaves vão juntas para o caminho (D121 item 2). ``digital`` tem caminho próprio (D94).
SEARCH: dict[str, Any] = {
    "path": ["{genero}", "{formatos}", "r-{regiao}", "{loja}"],
    "maps": {
        "genero": {"ficcao": "generos/ficcao"},
        "formatos": {"brochura": "brochura", "capa_dura": "capa-dura"},
    },
    "expand": ["formatos", "pontos"],
    "expand_objects": {"pontos": ["regiao", "loja"]},
    "expand_paths": {"formatos": {"digital": ["ebooks", "r-{regiao}", "{loja}"]}},
}

SUL_CENTRO = {"regiao": "sul", "loja": "centro"}
NORTE_PORTO = {"regiao": "norte", "loja": "porto"}


def dados_spec(
    search: dict[str, Any] | None = None, extract: dict[str, Any] | None = None
) -> dict[str, Any]:
    dados: dict[str, Any] = yaml.safe_load(SPEC.read_text(encoding="utf-8"))
    dados["robots_policy"] = "ignore"
    dados["search"] = json.loads(json.dumps(SEARCH if search is None else search))
    dados["pagination"] = {"param": "p", "start": 1, "max_pages": 3}
    dados["identity"] = "id"
    dados["extract"].update(extract or {})
    return dados


def spec_com(
    search: dict[str, Any] | None = None, extract: dict[str, Any] | None = None
) -> SourceSpec:
    return parse_spec(dados_spec(search, extract))


def urls(spec: SourceSpec, params: dict[str, Any]) -> list[str]:
    return [b.url for b in monta_buscas(spec, params)]


# ---------------------------------------------------------------- expand com objetos (item 2)


def test_chaves_do_objeto_vao_juntas_sem_produto() -> None:
    """Dois formatos x dois pontos = 4 buscas; nunca sul/porto nem norte/centro."""
    params = {
        "genero": "ficcao",
        "formatos": ["brochura", "digital"],
        "pontos": [SUL_CENTRO, NORTE_PORTO],
    }
    assert urls(spec_com(), params) == [
        f"{FIC}/brochura/r-sul/centro",
        f"{FIC}/brochura/r-norte/porto",
        f"{BASE}/ebooks/r-sul/centro",
        f"{BASE}/ebooks/r-norte/porto",
    ]


def test_objeto_repetido_e_lista_vazia() -> None:
    spec = spec_com()
    repetido = {"genero": "ficcao", "pontos": [SUL_CENTRO, dict(SUL_CENTRO)]}
    assert urls(spec, repetido) == [f"{FIC}/r-sul/centro"]
    # lista vazia ou ausente não multiplica, e os segmentos das chaves são omitidos
    assert urls(spec, {"genero": "ficcao", "pontos": []}) == [FIC]
    assert urls(spec, {"genero": "ficcao", "formatos": ["capa_dura"]}) == [f"{FIC}/capa-dura"]


def test_chave_do_objeto_tem_precedencia_sobre_o_parametro_de_mesmo_nome() -> None:
    params = {"genero": "ficcao", "regiao": "leste", "pontos": [SUL_CENTRO]}
    assert urls(spec_com(), params) == [f"{FIC}/r-sul/centro"]


@pytest.mark.parametrize(
    ("pontos", "trecho"),
    [
        (["sul"], "cada elemento deve ser um objeto"),
        ([{"regiao": "sul"}], "chaves regiao, esperado regiao, loja"),
        ([{**SUL_CENTRO, "cep": "1"}], "chaves cep, loja, regiao"),
        ([{"regiao": "sul", "loja": ["a"]}], "só o parâmetro de expand"),
        ({"regiao": "sul", "loja": "centro"}, "deve ser uma lista"),
    ],
)
def test_elemento_fora_do_formato_e_params_error(pontos: Any, trecho: str) -> None:
    with pytest.raises(ParamsError, match=trecho):
        monta_buscas(spec_com(), {"genero": "ficcao", "pontos": pontos})


@pytest.mark.parametrize(
    ("mudancas", "trecho"),
    [
        ({"expand_objects": {"regiao": ["loja"]}}, "não são de expand: regiao"),
        ({"expand_objects": {"pontos": []}}, "lista de chaves vazia"),
        ({"expand_objects": {"pontos": ["regiao", "regiao"]}}, "chave repetida: regiao"),
        ({"expand_objects": {"pontos": ["regiao", "formatos"]}}, "nome de um parâmetro de expand"),
        ({"expand_objects": {"pontos": ["regiao", "cep"]}}, "não aparece em path: cep"),
        (
            {"path": ["{genero}", "{formatos}", "r-{regiao}", "{loja}", "{pontos}"]},
            "não vai para o caminho",
        ),
        (
            {"expand_paths": {"pontos": {"x": ["y"]}}},
            "parâmetro de objetos não tem caminho próprio",
        ),
        # sem expand_objects, o parâmetro de expand precisa estar no caminho (como antes)
        ({"expand_objects": {}}, "expand 'pontos' não aparece em path"),
    ],
)
def test_spec_com_expand_objects_invalido(mudancas: dict[str, Any], trecho: str) -> None:
    with pytest.raises(SpecError, match=trecho):
        spec_com({**SEARCH, **mudancas})


def test_expand_objects_e_opcional() -> None:
    sem = {k: v for k, v in SEARCH.items() if k not in ("expand_objects", "expand_paths")}
    sem = {**sem, "path": ["{genero}", "{formatos}"], "expand": "formatos"}
    spec = spec_com(sem)
    assert spec.search is not None and spec.search.expand_objects == {}
    assert urls(spec, {"genero": "ficcao", "formatos": ["brochura"]}) == [f"{FIC}/brochura"]


# ---------------------------------------------------------------- marca de expansão (item 3)


class RelogioFalso:
    def __init__(self, t: float = T0) -> None:
        self.t = t

    def agora(self) -> float:
        return self.t

    async def dormir(self, segundos: float) -> None:
        self.t += max(0.0, segundos)


class Roteiro:
    """URL -> resposta; URL desconhecida responde 404. Guarda as URLs pedidas."""

    def __init__(self, respostas: dict[str, FetchResult]) -> None:
        self.respostas = respostas
        self.urls: list[str] = []

    async def fetch(self, url: str) -> FetchResult:
        self.urls.append(url)
        return self.respostas.get(url) or FetchResult(url=url, status=404, body=b"")


def html(lista: list[int], **chaves: Any) -> str:
    livros = [{"bookId": i, "title": f"Livro {i}", "price": "R$ 10,00"} for i in lista]
    page: dict[str, Any] = {"perPage": 2, "books": livros, "totalBooks": 99, **chaves}
    return f"<script>self.__next_f.push([1,{json.dumps(json.dumps({'page': page}))}])</script>"


def resp(url: str, lista: list[int], **chaves: Any) -> FetchResult:
    corpo = html(lista, **chaves).encode("utf-8")
    return FetchResult(url=url, status=200, body=corpo, url_final=url, duracao_s=0.2)


def p(url: str, n: int) -> str:
    return url if n == 1 else f"{url}?p={n}"


SEM_EXPAND: dict[str, Any] = {
    "path": ["{genero}"],
    "maps": {"genero": {"ficcao": "generos/ficcao"}},
}
MARCA = {"expansionLoc": {"index": 1}}


async def roda(spec: SourceSpec, respostas: dict[str, FetchResult]) -> tuple[RunResult, Roteiro]:
    rot = Roteiro(respostas)
    guard = Guard(spec, rot, relogio=RelogioFalso(), rng=random.Random(1))  # noqa: S311
    pipe = Pipeline(spec, FakeFetcher({}), lambda: datetime(2026, 12, 13, tzinfo=UTC), guard=guard)
    return await pipe.run_buscas(monta_buscas(spec, {"genero": "ficcao"})), rot


@pytest.mark.parametrize(
    ("valor", "marcada"),
    [
        ({"index": 22}, True),
        ({"title": "x"}, True),
        (22, True),
        (None, False),
        (False, False),
        ({}, False),
        ("", False),
    ],
)
def test_extrator_le_a_marca(valor: Any, marcada: bool) -> None:
    e = extract_rsc_json(html([1, 2], expansionLoc=valor), "books", expansion_key="expansionLoc")
    assert e.expandida is marcada
    assert extract_rsc_json(html([1, 2]), "books", expansion_key="expansionLoc").expandida is False
    # sem expansion_key, nada é conferido
    assert extract_rsc_json(html([1, 2], expansionLoc=valor), "books").expandida is False


def test_spec_aceita_expansion_key() -> None:
    assert spec_com(SEM_EXPAND).extract.expansion_key is None
    assert spec_com(SEM_EXPAND, {"expansion_key": "expansionLoc"}).extract.expansion_key == (
        "expansionLoc"
    )


async def test_pagina_com_a_marca_e_a_ultima_da_busca() -> None:
    """A página 2 traz a marca: os itens dela entram, e a 3 não é pedida."""
    spec = spec_com(SEM_EXPAND, {"expansion_key": "expansionLoc"})
    respostas = {
        p(FIC, 1): resp(FIC, [1, 2]),
        p(FIC, 2): resp(p(FIC, 2), [3, 4], **MARCA),
        p(FIC, 3): resp(p(FIC, 3), [5, 6]),
    }
    res, rot = await roda(spec, respostas)
    assert rot.urls == [p(FIC, 1), p(FIC, 2)]
    assert [i["id"] for i in res.itens] == ["1", "2", "3", "4"]
    assert (res.outcome, res.stop_reason, res.erros, res.avisos) == ("ok", "completed", [], {})
    assert [b.stop_reason for b in res.buscas] == ["completed"]


async def test_marca_na_primeira_pagina_encerra_ali() -> None:
    spec = spec_com(SEM_EXPAND, {"expansion_key": "expansionLoc"})
    respostas = {p(FIC, 1): resp(FIC, [1, 2], **MARCA), p(FIC, 2): resp(p(FIC, 2), [3, 4])}
    res, rot = await roda(spec, respostas)
    assert rot.urls == [FIC]
    assert [i["id"] for i in res.itens] == ["1", "2"]


async def test_sem_a_marca_ou_sem_expansion_key_a_paginacao_segue() -> None:
    respostas = {
        p(FIC, 1): resp(FIC, [1, 2], expansionLoc=None),
        p(FIC, 2): resp(p(FIC, 2), [3, 4], **MARCA),
        p(FIC, 3): resp(p(FIC, 3), [5, 6]),
    }
    com_chave = spec_com(SEM_EXPAND, {"expansion_key": "expansionLoc"})
    _, rot = await roda(com_chave, respostas)
    assert rot.urls == [p(FIC, 1), p(FIC, 2)]  # marca nula não conta
    res, rot = await roda(spec_com(SEM_EXPAND), respostas)
    assert rot.urls == [p(FIC, 1), p(FIC, 2), p(FIC, 3)]  # sem a chave na spec, nada para
    assert res.stop_reason == "max_pages"
