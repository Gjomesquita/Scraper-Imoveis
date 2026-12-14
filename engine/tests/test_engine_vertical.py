"""VerticalSpec: carga do YAML, validação de itens e a vertical de brinquedo ponta a ponta."""

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from scraper_engine import (
    ContextoPos,
    FakeFetcher,
    Pipeline,
    SpecError,
    VerticalSpec,
    load_spec,
    load_vertical,
    parse_vertical,
)
from scraper_engine.spec import erros_do_item, parse_spec

TOY = Path(__file__).parent / "fixtures" / "toy"
P1, P2 = "https://livraria.example/livros?p=1", "https://livraria.example/livros?p=2"


def relogio() -> datetime:
    return datetime(2026, 12, 6, 12, 0, 0, tzinfo=UTC)


def _vertical(campos: dict[str, Any], atributos: dict[str, Any] | None = None) -> VerticalSpec:
    data: dict[str, Any] = {"vertical": "v", "versao": 1, "campos": campos}
    if atributos is not None:
        data["atributos"] = atributos
    return parse_vertical(data)


# ---------------------------------------------------------------- modelo


def test_carrega_vertical_de_brinquedo_e_ignora_extensoes() -> None:
    v = load_vertical(TOY / "livros.vertical.yaml")
    assert v.vertical == "livros"
    assert v.versao == 1
    assert v.campos["id"].nulo is False
    assert v.campos["preco"].nulo is True  # padrão
    assert v.atributos["formato"].valores == ["capa_dura", "brochura", "outro"]


def test_aceita_x_em_qualquer_nivel() -> None:
    v = parse_vertical(
        {
            "vertical": "v",
            "versao": 1,
            "x-raiz": 1,
            "campos": {"a": {"tipo": "str", "x-rotulo": "A"}},
        }
    )
    assert list(v.campos) == ["a"]
    assert v.atributos == {}


@pytest.mark.parametrize(
    ("data", "trecho"),
    [
        ({"vertical": "v", "versao": 1, "campos": {"a": {"tipo": "texto"}}}, "campos.a.tipo"),
        ({"vertical": "v", "versao": 1, "campos": {"a": {"tipo": "enum"}}}, "valores"),
        (
            {"vertical": "v", "versao": 1, "campos": {"a": {"tipo": "enum", "valores": []}}},
            "valores",
        ),
        (
            {"vertical": "v", "versao": 1, "campos": {"a": {"tipo": "int", "valores": ["x"]}}},
            "valores",
        ),
        ({"vertical": "v", "versao": 1, "campos": {}, "desconhecido": 1}, "desconhecido"),
        (
            {"vertical": "v", "versao": 1, "campos": {"a": {"tipo": "str", "obrigatorio": 1}}},
            "obrigatorio",
        ),
        ({"vertical": "v", "versao": 1, "campos": {"coletado_em": {"tipo": "str"}}}, "implícitos"),
        ({"vertical": "v", "campos": {}}, "versao"),
    ],
)
def test_rejeita_vertical_invalida(data: dict[str, Any], trecho: str) -> None:
    with pytest.raises(SpecError, match=trecho):
        parse_vertical(data)


def test_rejeita_raiz_que_nao_e_mapeamento() -> None:
    with pytest.raises(SpecError, match="mapeamento"):
        parse_vertical([1, 2])


def test_load_vertical_com_arquivo_inexistente_e_yaml_malformado(tmp_path: Path) -> None:
    with pytest.raises(SpecError, match="não foi possível ler a vertical"):
        load_vertical(tmp_path / "nao_existe.yaml")
    ruim = tmp_path / "ruim.yaml"
    ruim.write_text("campos: [\n", encoding="utf-8")
    with pytest.raises(SpecError, match="YAML malformado"):
        load_vertical(ruim)


# ---------------------------------------------------------------- validação de item


def test_item_valido_nao_tem_erros() -> None:
    v = _vertical(
        {
            "s": {"tipo": "str"},
            "i": {"tipo": "int"},
            "c": {"tipo": "centavos"},
            "f": {"tipo": "float"},
            "b": {"tipo": "bool"},
            "d": {"tipo": "data_iso"},
            "e": {"tipo": "enum", "valores": ["x", "y"]},
        },
        {"n": {"tipo": "int"}},
    )
    item = {
        "fonte": "f",
        "vertical": "v",
        "s": "texto",
        "i": -3,
        "c": 0,
        "f": 2,  # int também é float válido
        "b": False,
        "d": "2026-12-06T12:00:00Z",
        "e": "y",
        "atributos": {"n": 7},
        "coletado_em": "2026-12-06T12:00:00Z",
    }
    assert erros_do_item(v, item) == []


@pytest.mark.parametrize(
    ("tipo", "valor"),
    [
        ("str", 1),
        ("int", "1"),
        ("int", True),
        ("int", 1.0),
        ("centavos", -1),
        ("centavos", True),
        ("centavos", 1.5),
        ("float", "1.5"),
        ("float", False),
        ("bool", 1),
        ("data_iso", "2026-12-06"),
        ("data_iso", "2026-12-06T12:00:00+00:00"),
        ("data_iso", "2026-13-40T12:00:00Z"),
        ("data_iso", 1700000000),
    ],
)
def test_erro_de_tipo(tipo: str, valor: Any) -> None:
    v = _vertical({"a": {"tipo": tipo}})
    assert erros_do_item(v, {"a": valor}) == ["a:tipo"]


def test_enum_com_valor_fora_e_com_tipo_errado() -> None:
    v = _vertical({"e": {"tipo": "enum", "valores": ["x"]}})
    assert erros_do_item(v, {"e": "z"}) == ["e:valor_fora_do_enum"]
    assert erros_do_item(v, {"e": 1}) == ["e:tipo"]


def test_nulo() -> None:
    v = _vertical({"obrig": {"tipo": "str", "nulo": False}, "opc": {"tipo": "str"}})
    assert erros_do_item(v, {"obrig": None, "opc": None}) == ["obrig:nulo"]
    assert erros_do_item(v, {}) == ["obrig:nulo"]  # ausente com nulo: false
    assert erros_do_item(v, {"obrig": "x"}) == []  # ausente com nulo: true não é erro


def test_nao_declarado_inclusive_em_atributos() -> None:
    v = _vertical({"a": {"tipo": "str"}}, {"n": {"tipo": "int", "nulo": False}})
    item = {
        "fonte": "f",
        "vertical": "v",
        "a": "x",
        "extra": 1,
        "atributos": {"n": "sete", "outro": 2},
        "coletado_em": "2026-12-06T12:00:00Z",
    }
    assert erros_do_item(v, item) == [
        "extra:nao_declarado",
        "atributos.n:tipo",
        "atributos.outro:nao_declarado",
    ]
    assert erros_do_item(v, {"a": "x"}) == ["atributos.n:nulo"]  # sem atributos no item


def test_atributos_que_nao_e_dicionario() -> None:
    v = _vertical({"a": {"tipo": "str"}})
    assert erros_do_item(v, {"atributos": [1]}) == ["atributos:tipo"]


# ---------------------------------------------------------------- Pipeline


def _spec_minima(vertical: str = "v") -> Any:
    return parse_spec(
        {
            "source": "s",
            "vertical": vertical,
            "extract": {"type": "rsc_json", "items_key": "i"},
            "fields": {"a": {"path": "a"}},
        }
    )


def test_pipeline_rejeita_vertical_diferente_da_spec() -> None:
    with pytest.raises(SpecError, match="vertical"):
        Pipeline(_spec_minima("outra"), FakeFetcher({}), relogio, vertical=_vertical({}))


async def test_pipeline_conta_erros_de_schema_sem_descartar() -> None:
    import json

    payload = {"i": [{"a": 1}, {"a": "ok"}, {"a": None}]}
    html = f"<script>self.__next_f.push([1,{json.dumps(json.dumps(payload))}])</script>"
    v = _vertical({"a": {"tipo": "str", "nulo": False}})
    res = await Pipeline(_spec_minima(), FakeFetcher({"u": html}), relogio, vertical=v).run("u")
    assert len(res.itens) == 3
    assert res.erros_schema == {"a:tipo": 1, "a:nulo": 1}
    assert res.ok


async def test_sem_vertical_nao_valida() -> None:
    res = await Pipeline(load_spec(TOY / "livros.yaml"), _fake(), relogio).run([P1, P2])
    assert res.erros_schema == {}


def _fake() -> FakeFetcher:
    return FakeFetcher({P1: TOY / "pagina_1.html", P2: TOY / "pagina_2.html"})


def _centavos_por_pagina(item: dict[str, Any], ctx: ContextoPos) -> dict[str, Any]:
    preco, paginas = item.get("preco"), item.get("paginas")
    if isinstance(preco, int) and isinstance(paginas, int) and paginas > 0:
        item["centavos_por_pagina"] = round(preco / paginas, 2)
    return item


@pytest.mark.parametrize("posprocessadores", [(), (_centavos_por_pagina,)])
async def test_vertical_de_brinquedo_ponta_a_ponta_sem_erros_de_schema(
    posprocessadores: tuple[Any, ...],
) -> None:
    p = Pipeline(
        load_spec(TOY / "livros.yaml"),
        _fake(),
        relogio,
        vertical=load_vertical(TOY / "livros.vertical.yaml"),
        posprocessadores=posprocessadores,
    )
    res = await p.run([P1, P2])
    assert res.ok
    assert len(res.itens) == 3
    assert res.erros_schema == {}
    if posprocessadores:
        assert [i["centavos_por_pagina"] for i in res.itens] == [23.99, 482.03, 10000.01]
        assert list(res.itens[0])[-3:] == ["centavos_por_pagina", "atributos", "coletado_em"]
