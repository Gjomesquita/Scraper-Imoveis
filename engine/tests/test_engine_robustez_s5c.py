"""S5c no engine: exclusão declarada na spec (D87), detector de itens ubíquos (D89),
conferência da página servida pelo canônico (D90) e parada por índice de página (D91).
Sem rede: HTML sintético, fetcher roteirizado e relógio falso, na vertical de brinquedo."""

from __future__ import annotations

import io
import json
import random
import sys
from datetime import UTC, datetime
from importlib.metadata import EntryPoint
from pathlib import Path
from typing import Any

import pytest
import yaml
from scraper_engine import (
    GRUPO_VERTICAIS,
    Pipeline,
    VerticalRegistrada,
    descobrir_vertical,
    monta_buscas,
)
from scraper_engine.cli import main
from scraper_engine.errors import SpecError
from scraper_engine.extract import extract_rsc_json
from scraper_engine.fetch.base import FakeFetcher, FetchResult
from scraper_engine.fetch.guard import Guard
from scraper_engine.pipeline import canonico_coerente
from scraper_engine.result import RunResult
from scraper_engine.spec import parse_spec
from scraper_engine.spec.models import ExcludeSpec, SourceSpec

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
    },
    "pagination": {"param": "p", "start": 1, "max_pages": 3},
    "identity": "id",
}

#: Regra de exclusão genérica: livro patrocinado tem o par ``sponsor`` em ``details``.
PATROCINADO = {
    "motivo": "patrocinado",
    "quando": {"from": "details", "name_key": "key", "value_key": "val", "name": "sponsor"},
}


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


def livro(i: int, **extra: Any) -> dict[str, Any]:
    return {"bookId": i, "title": f"Livro {i}", "price": "R$ 10,00", **extra}


def patrocinado(i: int) -> dict[str, Any]:
    return livro(i, details=[{"key": "sponsor", "val": "Editora X"}])


def html(livros: list[Any], total: int | None = 99, por_pagina: int = 10, **chaves: Any) -> str:
    page: dict[str, Any] = {"perPage": por_pagina, "books": livros, **chaves}
    if total is not None:
        page["totalBooks"] = total
    return f"<script>self.__next_f.push([1,{json.dumps(json.dumps({'page': page}))}])</script>"


def resp(
    url: str, livros: list[Any], total: int | None = 99, por_pagina: int = 10, **chaves: Any
) -> FetchResult:
    corpo = html(livros, total, por_pagina, **chaves).encode("utf-8")
    return FetchResult(url=url, status=200, body=corpo, url_final=url, duracao_s=0.2)


def ids(
    url: str, lista: list[int], total: int | None = 99, por_pagina: int = 10, **chaves: Any
) -> FetchResult:
    return resp(url, [livro(i) for i in lista], total, por_pagina, **chaves)


def dados_spec(extract: dict[str, Any] | None = None, **mudancas: Any) -> dict[str, Any]:
    dados: dict[str, Any] = yaml.safe_load(SPEC.read_text(encoding="utf-8"))
    dados["robots_policy"] = "ignore"
    dados.update(json.loads(json.dumps(BLOCOS)))
    dados["extract"].update(extract or {})
    dados.update(mudancas)
    return dados


def spec_com(extract: dict[str, Any] | None = None, **mudancas: Any) -> SourceSpec:
    return parse_spec(dados_spec(extract, **mudancas))


def iso() -> datetime:
    return datetime(2026, 12, 10, 12, 0, 0, tzinfo=UTC)


async def roda(
    params: dict[str, Any],
    respostas: dict[str, FetchResult],
    spec: SourceSpec,
    max_pages: int | None = None,
) -> tuple[RunResult, Roteiro]:
    rot = Roteiro(respostas)
    guard = Guard(spec, rot, relogio=RelogioFalso(), rng=random.Random(1))  # noqa: S311
    pipe = Pipeline(spec, FakeFetcher({}), iso, guard=guard, params=params)
    return await pipe.run_buscas(monta_buscas(spec, params), max_pages), rot


def p(url: str, n: int) -> str:
    return url if n == 1 else f"{url}?p={n}"


def _regras(*regras: dict[str, Any]) -> list[ExcludeSpec]:
    return [ExcludeSpec.model_validate(r) for r in regras]


# ---------------------------------------------------------------- spec (D87, D90, D91)


def test_campos_novos_sao_opcionais() -> None:
    ext = spec_com().extract
    assert (ext.exclude, ext.canonical_key, ext.page_index_key) == ([], None, None)


def test_spec_aceita_os_campos_novos() -> None:
    ext = spec_com(
        {
            "exclude": [PATROCINADO, {"motivo": "x", "quando": {"path": "a.b", "in": [1, 2]}}],
            "canonical_key": "canonicalUrl",
            "page_index_key": "pageIndex",
        }
    ).extract
    assert [r.motivo for r in ext.exclude] == ["patrocinado", "x"]
    assert ext.exclude[0].quando.operador() == ("exists", True)
    assert ext.exclude[1].quando.operador() == ("in", [1, 2])
    assert (ext.canonical_key, ext.page_index_key) == ("canonicalUrl", "pageIndex")


@pytest.mark.parametrize(
    ("quando", "trecho"),
    [
        ({"path": "a"}, "exige um operador"),
        ({"path": "a", "exists": True, "equals": 1}, "um operador por condição"),
        ({"path": "a", "exists": None}, "exists deve ser"),
        ({"path": "a", "in": None}, "in deve ser"),
        ({"from": "d", "name_key": "k", "value_key": "v"}, "exige from, name_key"),
        ({"path": "a", "from": "d", "name_key": "k", "value_key": "v", "name": "n"}, "um dos"),
        ({}, "um dos dois"),
        ({"path": "a", "contains": 1}, "contains"),
    ],
)
def test_condicao_invalida(quando: dict[str, Any], trecho: str) -> None:
    with pytest.raises(SpecError, match=trecho):
        spec_com({"exclude": [{"motivo": "m", "quando": quando}]})


@pytest.mark.parametrize("motivo", ["", "com espaco", "dois:pontos"])
def test_motivo_invalido(motivo: str) -> None:
    with pytest.raises(SpecError, match="motivo"):
        spec_com({"exclude": [{"motivo": motivo, "quando": {"path": "a", "exists": True}}]})


# ---------------------------------------------------------------- operadores (D87)


@pytest.mark.parametrize(
    ("quando", "excluidos"),
    [
        # brutos: 1 com tag "promo", 2 com tag "novo", 3 sem tag, 4 com tag vazia, 5 com tag True
        ({"path": "tag", "exists": True}, [1, 2, 5]),
        ({"path": "tag", "exists": False}, [3, 4]),
        ({"path": "tag", "equals": "promo"}, [1]),
        ({"path": "tag", "in": ["promo", "novo"]}, [1, 2]),
        ({"path": "tag", "equals": 1}, []),  # booleano não é igual a inteiro
        ({"path": "tag", "equals": True}, [5]),
        # par nome/valor numa lista: só presença (padrão), igual a um valor ou num conjunto
        ({"from": "details", "name_key": "key", "value_key": "val", "name": "sponsor"}, [1, 2]),
        (
            {
                "from": "details",
                "name_key": "key",
                "value_key": "val",
                "name": "sponsor",
                "equals": "B",
            },
            [2],
        ),
        (
            {
                "from": "details",
                "name_key": "key",
                "value_key": "val",
                "name": "sponsor",
                "in": ["A", "Z"],
            },
            [1],
        ),
        (
            {
                "from": "details",
                "name_key": "key",
                "value_key": "val",
                "name": "sponsor",
                "exists": False,
            },
            [3, 4, 5],
        ),
    ],
)
def test_cada_operador_de_exclude(quando: dict[str, Any], excluidos: list[int]) -> None:
    brutos = [
        livro(
            1, tag="promo", details=[{"key": "isbn", "val": "1"}, {"key": "sponsor", "val": "A"}]
        ),
        livro(2, tag="novo", details=[{"key": "sponsor", "val": "B"}]),
        livro(3, details=[{"key": "isbn", "val": "3"}]),
        livro(4, tag="", details="não é lista"),
        livro(5, tag=True, details=[{"key": "sponsor", "val": ""}]),
    ]
    e = extract_rsc_json(
        html(brutos), "books", ["bookId"], exclude=_regras({"motivo": "m", "quando": quando})
    )
    assert sorted(b["bookId"] for b in brutos if b not in e.itens) == excluidos
    assert e.excluidos == len(excluidos)
    assert e.descartados == ({"exclude:m": len(excluidos)} if excluidos else {})
    assert (e.itens_brutos, e.considerados) == (5, 5 - len(excluidos))


def test_exclude_depois_do_require_e_primeira_regra_vence() -> None:
    brutos = [
        {"title": "sem id", "tag": "promo"},  # cai no require, não no exclude
        livro(1, tag="promo"),
        livro(2, tag="promo", details=[{"key": "sponsor", "val": "A"}]),
        livro(3),
        "não é objeto",
    ]
    regras = _regras(
        {"motivo": "promocao", "quando": {"path": "tag", "equals": "promo"}}, PATROCINADO
    )
    e = extract_rsc_json(html(brutos), "books", ["bookId"], exclude=regras)
    assert [i["bookId"] for i in e.itens] == [3]
    assert e.descartados == {"sem:bookId": 1, "exclude:promocao": 2, "item_nao_objeto": 1}
    assert (e.itens_brutos, e.excluidos, e.considerados) == (5, 2, 3)


# ---------------------------------------------------------------- pipeline: contagem e razão


async def _uma_pagina(spec: SourceSpec, resposta: FetchResult) -> RunResult:
    rot = Roteiro({FIC: resposta})
    guard = Guard(spec, rot, relogio=RelogioFalso(), rng=random.Random(1))  # noqa: S311
    return await Pipeline(spec, FakeFetcher({}), iso, guard=guard).run(FIC)


async def test_excluidos_contam_por_motivo_e_saem_do_denominador() -> None:
    # 5 brutos: 3 patrocinados, 1 válido, 1 sem id. Com os excluídos no denominador a razão
    # seria 1/5 = 0,2 (abaixo de 0,5); sem eles é 1/2 = 0,5.
    livros = [patrocinado(1), patrocinado(2), patrocinado(3), livro(4), {"title": "sem id"}]
    res = await _uma_pagina(spec_com({"exclude": [PATROCINADO]}), resp(FIC, livros))
    assert (res.outcome, res.paginas[0].tipo, res.erros) == ("ok", "ok", [])
    assert [i["id"] for i in res.itens] == ["4"]
    assert res.descartados_por_motivo == {"exclude:patrocinado": 3, "sem:bookId": 1}
    assert res.itens_brutos == 5


async def test_sem_exclude_a_mesma_pagina_e_layout_broken() -> None:
    livros = [livro(4), {"title": "a"}, {"title": "b"}, {"title": "c"}, {"title": "d"}]
    res = await _uma_pagina(spec_com(), resp(FIC, livros))
    assert res.paginas[0].tipo == "layout_broken"
    assert "1 de 5 itens válidos" in (res.paginas[0].erro or "")


async def test_razao_baixa_entre_os_considerados_continua_layout_broken() -> None:
    livros = [patrocinado(1), livro(2), {"title": "a"}, {"title": "b"}, {"title": "c"}]
    res = await _uma_pagina(spec_com({"exclude": [PATROCINADO]}), resp(FIC, livros))
    assert res.paginas[0].tipo == "layout_broken"
    assert "1 de 4 itens válidos" in (res.paginas[0].erro or "")


@pytest.mark.parametrize(
    ("total", "tipo", "descartados"),
    [(None, "layout_broken", {}), (0, "ok", {"exclude:patrocinado": 1})],
)
async def test_pagina_so_com_excluidos_segue_a_regra_da_pagina_vazia(
    total: int | None, tipo: str, descartados: dict[str, int]
) -> None:
    # como a página vazia: sem total 0 é layout_broken e não é consumida (nada contado)
    res = await _uma_pagina(
        spec_com({"exclude": [PATROCINADO]}), resp(FIC, [patrocinado(1)], total=total)
    )
    assert res.paginas[0].tipo == tipo
    assert res.descartados_por_motivo == descartados


# ---------------------------------------------------------------- itens ubíquos (D89)

DOIS_FORMATOS = {"genero": "ficcao", "formatos": ["brochura", "capa_dura"]}


async def test_ubiquo_por_aparecer_em_duas_buscas() -> None:
    respostas = {
        BRO: ids(BRO, [1, 9, 2], total=3),
        DURA: ids(DURA, [3, 4, 9], total=3),
    }
    res, _ = await roda(DOIS_FORMATOS, respostas, spec_com())
    assert res.avisos == {"itens_ubiquos": 1}
    assert res.itens_ubiquos == ["9"]
    assert res.duplicados == 1  # nada além da deduplicação da D82 é descartado
    assert res.outcome == "ok"


async def test_ubiquo_na_mesma_posicao_em_duas_paginas_da_busca() -> None:
    respostas = {
        p(FIC, 1): ids(FIC, [1, 9, 2, 8]),
        p(FIC, 2): ids(p(FIC, 2), [3, 9, 4, 8]),
        p(FIC, 3): ids(p(FIC, 3), [5, 6, 9, 7]),
    }
    res, _ = await roda({"genero": "ficcao"}, respostas, spec_com())
    assert res.avisos == {"itens_ubiquos": 2}
    assert res.itens_ubiquos == ["9", "8"]
    assert [i["id"] for i in res.itens] == ["1", "9", "2", "8", "3", "4", "5", "6", "7"]


async def test_sem_ubiquo_quando_a_camada_1_ja_excluiu() -> None:
    respostas = {
        p(BRO, 1): resp(BRO, [livro(1), patrocinado(9), livro(2)], total=6, por_pagina=3),
        p(BRO, 2): resp(p(BRO, 2), [livro(3), patrocinado(9), livro(4)], total=6, por_pagina=3),
        p(DURA, 1): resp(DURA, [livro(5), patrocinado(9)], total=2),
    }
    res, _ = await roda(DOIS_FORMATOS, respostas, spec_com({"exclude": [PATROCINADO]}))
    assert res.avisos == {}
    assert res.itens_ubiquos == []
    assert res.descartados_por_motivo == {"exclude:patrocinado": 3}
    assert [i["id"] for i in res.itens] == ["1", "2", "3", "4", "5"]


async def test_mesmos_ids_em_posicoes_diferentes_nao_sao_ubiquos() -> None:
    respostas = {
        p(FIC, 1): ids(FIC, [1, 9, 2], total=6, por_pagina=3),
        p(FIC, 2): ids(p(FIC, 2), [9, 3, 4], total=6, por_pagina=3),
    }
    res, _ = await roda({"genero": "ficcao"}, respostas, spec_com())
    assert (res.avisos, res.itens_ubiquos, res.duplicados) == ({}, [], 1)


def test_ubiquos_nas_estatisticas_do_cli(tmp_path: Path) -> None:
    respostas = {BRO: ids(BRO, [1, 9], total=2), DURA: ids(DURA, [3, 9], total=2)}
    _, _, err, _ = _cli(tmp_path, "--params", json.dumps(DOIS_FORMATOS), respostas=respostas)
    st = _stats(err)
    assert (st["avisos"], st["itens_ubiquos"]) == ({"itens_ubiquos": 1}, ["9"])


# ---------------------------------------------------------------- canônico (D90)


@pytest.mark.parametrize(
    ("pedida", "canonico", "coerente"),
    [
        (FIC, FIC, True),
        (f"{FIC}?p=2&q=x", FIC, True),  # a consulta não entra
        (f"{FIC}/", "/livros/generos/ficcao", True),  # sem host e sem barra final
        (FIC, f"{FIC}/mais/um", True),  # canônico com segmentos a mais
        (f"{BASE}/autor-Ana%20Maria", f"{BASE}/autor-Ana Maria", True),  # %xx decodificado
        (f"{FIC}/regiao-inexistente", FIC, False),  # busca mais ampla no lugar da pedida
        (FIC, f"{BASE}/generos/tecnico", False),
        (FIC, "https://outro.example/x/livros/generos/ficcao", False),
        (FIC, f"{BASE}/generos/ficcao-e-poesia", False),  # prefixo só por segmento inteiro
    ],
)
def test_regra_do_canonico_coerente(pedida: str, canonico: str, coerente: bool) -> None:
    assert canonico_coerente(pedida, canonico) is coerente


async def test_canonico_coerente_aproveita_a_pagina() -> None:
    spec = spec_com({"canonical_key": "canonicalUrl"})
    respostas = {FIC: ids(FIC, [1, 2], total=2, canonicalUrl=FIC)}
    res, _ = await roda({"genero": "ficcao"}, respostas, spec)
    assert (res.outcome, len(res.itens), res.erros) == ("ok", 2, [])


async def test_canonico_incoerente_e_unexpected_redirect_e_conta_no_disjuntor() -> None:
    spec = spec_com({"canonical_key": "canonicalUrl"})
    respostas = {
        BRO: ids(BRO, [1, 2], total=2, canonicalUrl=BASE),  # fallback silencioso
        DURA: ids(DURA, [3, 4], total=2, canonicalUrl=DURA),
    }
    res, rot = await roda(DOIS_FORMATOS, respostas, spec)
    assert rot.urls == [BRO, DURA]  # sem retentativa
    assert [pg.tipo for pg in res.paginas] == ["unexpected_redirect", "ok"]
    assert res.paginas[0].itens_brutos == 0 and res.paginas[0].itens == 0
    assert [i["id"] for i in res.itens] == ["3", "4"]  # a página incoerente nunca vira resultado
    assert (res.outcome, res.stop_reason) == ("partial", "error")
    assert [b.stop_reason for b in res.buscas] == ["error", "completed"]
    assert res.falhas_por_tipo == {"unexpected_redirect": 1}
    assert res.avisos == {}  # nem below_min nem outro aviso sai da página recusada


async def test_canonico_incoerente_fica_no_disjuntor() -> None:
    spec = spec_com({"canonical_key": "canonicalUrl"})
    respostas = {FIC: ids(FIC, [1, 2], total=2, canonicalUrl=BASE)}
    res, _ = await roda({"genero": "ficcao"}, respostas, spec)
    assert res.disjuntor is not None
    assert res.disjuntor["falhas"] == {"unexpected_redirect": 1}


async def test_canonico_ausente_no_payload_nao_e_conferido() -> None:
    spec = spec_com({"canonical_key": "canonicalUrl"})
    res, _ = await roda({"genero": "ficcao"}, {FIC: ids(FIC, [1, 2], total=2)}, spec)
    assert (res.outcome, len(res.itens), res.erros) == ("ok", 2, [])


async def test_sem_canonical_key_nada_e_conferido() -> None:
    respostas = {FIC: ids(FIC, [1, 2], total=2, canonicalUrl=BASE)}
    res, _ = await roda({"genero": "ficcao"}, respostas, spec_com())
    assert (res.outcome, len(res.itens)) == ("ok", 2)


async def test_canonico_tambem_vale_na_lista_de_urls() -> None:
    spec = spec_com({"canonical_key": "canonicalUrl"})
    res = await _uma_pagina(spec, ids(FIC, [1, 2], total=2, canonicalUrl=BASE))
    assert (res.outcome, res.paginas[0].tipo) == ("failed", "unexpected_redirect")


# ---------------------------------------------------------------- índice da página (D91)


async def test_pagina_diferente_da_pedida_encerra_a_busca_sem_aproveitar() -> None:
    spec = spec_com({"page_index_key": "pageIndex"})
    respostas = {
        p(FIC, 1): ids(FIC, [1, 2], pageIndex=1),
        p(FIC, 2): ids(p(FIC, 2), [3, 4], pageIndex=2),
        p(FIC, 3): ids(p(FIC, 3), [5, 6], pageIndex=2),  # teto da fonte: serviu a 2 de novo
        p(FIC, 4): ids(p(FIC, 4), [7, 8], pageIndex=4),
    }
    res, rot = await roda({"genero": "ficcao"}, respostas, spec, max_pages=5)
    assert rot.urls == [p(FIC, 1), p(FIC, 2), p(FIC, 3)]
    assert [i["id"] for i in res.itens] == ["1", "2", "3", "4"]
    assert res.avisos == {"pagina_diferente_da_pedida": 1}
    assert (res.outcome, res.stop_reason, res.erros) == ("ok", "completed", [])
    assert [(pg.tipo, pg.itens_brutos, pg.itens) for pg in res.paginas][2] == ("ok", 0, 0)
    assert res.buscas[0].como_dict() == {
        "url": FIC,
        "paginas": 3,
        "itens": 4,
        "duplicados": 0,
        "stop_reason": "completed",
    }


async def test_indice_com_start_zero() -> None:
    dados = dados_spec({"page_index_key": "pageIndex"})
    dados["pagination"] = {"param": "o", "start": 0, "max_pages": 2}
    spec = parse_spec(dados)
    respostas = {
        FIC: ids(FIC, [1, 2], pageIndex=0),
        f"{FIC}?o=1": ids(f"{FIC}?o=1", [3, 4], pageIndex=1),
    }
    res, _ = await roda({"genero": "ficcao"}, respostas, spec)
    assert (len(res.itens), res.avisos, res.stop_reason) == (4, {}, "max_pages")


async def test_indice_ausente_ou_sem_page_index_key_nao_para() -> None:
    respostas = {
        p(FIC, 1): ids(FIC, [1, 2], pageIndex=7),
        p(FIC, 2): ids(p(FIC, 2), [3, 4]),
    }
    for spec, n in ((spec_com(), 4), (spec_com({"page_index_key": "pageIndex"}), 0)):
        res, _ = await roda({"genero": "ficcao"}, respostas, spec, max_pages=2)
        assert len(res.itens) == n
    # com a chave, a 1ª página (índice 7, pedido 1) já para; sem a chave no payload, segue
    res, _ = await roda(
        {"genero": "ficcao"},
        {p(FIC, 1): ids(FIC, [1, 2]), p(FIC, 2): ids(p(FIC, 2), [3, 4])},
        spec_com({"page_index_key": "pageIndex"}),
        max_pages=2,
    )
    assert (len(res.itens), res.avisos) == (4, {})


# ---------------------------------------------------------------- CLI (estatísticas)


def _toy(nome: str) -> VerticalRegistrada:
    sys.path.insert(0, str(TOY))
    try:
        ep = EntryPoint(name="livros", value="livros_brinquedo:VERTICAL", group=GRUPO_VERTICAIS)
        return descobrir_vertical(nome, [ep])
    finally:
        sys.path.remove(str(TOY))


def _cli(
    tmp_path: Path, *args: str, respostas: dict[str, FetchResult]
) -> tuple[int, list[dict[str, Any]], list[dict[str, Any]], Roteiro]:
    arquivo = tmp_path / "livros_busca.yaml"
    arquivo.write_text(yaml.safe_dump(dados_spec()), encoding="utf-8")
    out, err = io.BytesIO(), io.StringIO()
    rot = Roteiro(respostas)
    codigo = main(
        ["scrape", "--spec", str(arquivo), *args],
        stdout=out,
        stderr=err,
        stdin=io.StringIO(""),
        carregar_vertical=_toy,
        fetcher_http=rot,
        relogio=RelogioFalso(),
        rng=random.Random(1),  # noqa: S311
        verifica_ignorado=lambda _: True,
    )
    itens = [json.loads(x) for x in out.getvalue().decode("utf-8").splitlines()]
    return codigo, itens, [json.loads(x) for x in err.getvalue().splitlines()], rot


def _stats(err: list[dict[str, Any]]) -> dict[str, Any]:
    achados = [r for r in err if r.get("tipo") == "estatisticas"]
    assert len(achados) == 1
    return achados[0]
