"""Tabela de casos dos normalizadores, atributos/enum e cadeia."""

from typing import Any

import pytest
from scraper_engine.errors import NormalizationError
from scraper_engine.normalize import apply_chain, get_normalizer, map_attributes
from scraper_engine.normalize.attributes import match_enum
from scraper_engine.spec import parse_spec


@pytest.mark.parametrize(
    "nome, entrada, esperado",
    [
        ("money_br", "R$ 4.886", 488600),
        ("money_br", "R$ 9.000,01", 900001),
        ("money_br", "R$ 0", 0),
        ("money_br", "R$ 1.234,5", 123450),
        ("money_br", "1500", 150000),
        ("money_br", 12, 1200),
        ("money_br", 12.34, 1234),
        ("money_br", None, None),
        ("money_br", "", None),
        ("money_br", "   ", None),
        ("area_m2", "64 m²", 64.0),
        ("area_m2", "64,5m²", 64.5),
        ("area_m2", "12.5 m2", 12.5),
        ("area_m2", 80, 80.0),
        ("area_m2", None, None),
        ("area_m2", "", None),
        ("int_first", "3 quartos", 3),
        ("int_first", "2", 2),
        ("int_first", "de 4 a 6", 4),
        ("int_first", 7, 7),
        ("int_first", None, None),
        ("int_first", "", None),
        ("epoch_to_iso", 1700000000, "2023-11-14T22:13:20Z"),
        ("epoch_to_iso", "1700000000", "2023-11-14T22:13:20Z"),
        ("epoch_to_iso", 0, "1970-01-01T00:00:00Z"),
        ("epoch_to_iso", None, None),
        ("str", 101, "101"),
        ("str", "a", "a"),
        ("str", None, None),
    ],
)
def test_normalizadores(nome: str, entrada: Any, esperado: Any) -> None:
    resultado = get_normalizer(nome)(entrada)
    assert resultado == esperado
    assert type(resultado) is type(esperado)


@pytest.mark.parametrize(
    "nome, entrada",
    [
        ("money_br", "grátis"),
        ("money_br", "1,2,3"),
        ("money_br", True),
        ("area_m2", "sem número"),
        ("int_first", "nenhum"),
        ("epoch_to_iso", "abc"),
        ("epoch_to_iso", 10**30),
        ("epoch_to_iso", True),
    ],
)
def test_parse_invalido_levanta_erro_de_normalizacao(nome: str, entrada: Any) -> None:
    with pytest.raises(NormalizationError):
        get_normalizer(nome)(entrada)


def test_normalizador_desconhecido() -> None:
    with pytest.raises(KeyError, match="desconhecido"):
        get_normalizer("nao_existe")


def test_cadeia_para_no_none() -> None:
    assert apply_chain(None, ["money_br", "str"]) is None
    assert apply_chain("R$ 5", ["money_br", "str"]) == "500"


ENUM = {"apto": ["apartamento", "kitchenette"], "casa": ["casa", "sobrado"]}


@pytest.mark.parametrize(
    "valor, esperado",
    [
        ("Apartamento padrão", "apto"),
        ("CASA térrea", "casa"),
        ("Sobrado", "casa"),
        ("Kitchenette/Studio", "apto"),
        ("Casa e apartamento", "apto"),  # primeira correspondência na ordem do mapa
        ("Galpão", "outro"),
        (None, None),
    ],
)
def test_match_enum(valor: Any, esperado: Any) -> None:
    assert match_enum(valor, ENUM, "outro") == esperado


def test_match_enum_insensivel_a_acento() -> None:
    assert match_enum("PADRÃO", {"p": ["padrao"]}, None) == "p"
    assert match_enum("padrao", {"p": ["PADRÃO"]}, None) == "p"
    assert match_enum("zzz", ENUM, None) is None


def _spec_attrs() -> Any:
    spec = parse_spec(
        {
            "source": "s",
            "vertical": "v",
            "extract": {"type": "rsc_json", "items_key": "i"},
            "fields": {},
            "attributes": {
                "from": "props",
                "name_key": "n",
                "value_key": "v",
                "map": {
                    "tipo": {
                        "field": "tipo",
                        "raw_field": "tipo_bruto",
                        "enum": ENUM,
                        "enum_default": "outro",
                    },
                    "qtd": {"field": "quantidade", "parse": ["int_first"]},
                },
            },
        }
    )
    return spec.attributes


def test_atributos_mapeiam_e_omitem_ausentes() -> None:
    bruto = {"props": [{"n": "tipo", "v": "Sobrado geminado"}, {"n": "ignorado", "v": "x"}]}
    assert map_attributes(bruto, _spec_attrs()) == {
        "tipo": "casa",
        "tipo_bruto": "Sobrado geminado",
    }
    assert map_attributes({"props": []}, _spec_attrs()) == {}
    assert map_attributes({}, _spec_attrs()) == {}


def test_atributos_default_e_erros_contados() -> None:
    erros: list[str] = []
    defaults: list[str] = []
    bruto = {"props": [{"n": "tipo", "v": "Galpão"}, {"n": "qtd", "v": "muitos"}]}
    saida = map_attributes(bruto, _spec_attrs(), erros.append, defaults.append)
    assert saida == {"tipo": "outro", "tipo_bruto": "Galpão", "quantidade": None}
    assert erros == ["quantidade"]
    assert defaults == ["tipo"]
