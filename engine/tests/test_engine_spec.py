"""Testes da spec: validação, extensões x-*, tipos e mensagens de erro."""

from datetime import date
from pathlib import Path
from typing import Any

import pytest
from scraper_engine.errors import SpecError
from scraper_engine.spec import load_spec, parse_spec

TOY = Path(__file__).parent / "fixtures" / "toy" / "livros.yaml"


def _base() -> dict[str, Any]:
    return {
        "source": "s",
        "vertical": "v",
        "extract": {"type": "rsc_json", "items_key": "items"},
        "fields": {"id": {"path": "id"}},
    }


def test_carrega_spec_de_brinquedo() -> None:
    spec = load_spec(TOY)
    assert spec.source == "livraria-exemplo"
    assert spec.robots_policy == "strict"
    assert spec.last_verified == date(2026, 12, 5)
    assert isinstance(spec.last_verified, date)
    assert spec.extract.total_key == "totalBooks"
    assert spec.attributes is not None
    assert spec.attributes.from_ == "details"
    assert list(spec.fields) == [
        "id",
        "titulo",
        "preco",
        "paginas",
        "autor",
        "capa",
        "publicado_em",
    ]


def test_padroes() -> None:
    spec = parse_spec(_base())
    assert spec.robots_policy == "strict"
    assert spec.fields["id"].parse == []
    assert spec.extract.require == []
    assert spec.attributes is None


def test_rejeita_campo_desconhecido() -> None:
    dados = _base() | {"inesperado": 1}
    with pytest.raises(SpecError, match="inesperado"):
        parse_spec(dados)


def test_rejeita_campo_desconhecido_aninhado() -> None:
    dados = _base()
    dados["fields"]["id"]["tipo"] = "x"
    with pytest.raises(SpecError, match="fields.id.tipo"):
        parse_spec(dados)


def test_aceita_e_ignora_extensoes_x() -> None:
    dados = _base() | {"x-platform": {"a": 1}}
    dados["fields"]["id"]["x-dica"] = "ok"
    spec = parse_spec(dados)
    assert not hasattr(spec, "x-platform")
    assert "x-dica" not in spec.fields["id"].model_dump()


@pytest.mark.parametrize("campo, valor", [("robots_policy", "talvez"), ("last_verified", "ontem")])
def test_valores_invalidos(campo: str, valor: str) -> None:
    with pytest.raises(SpecError, match=campo):
        parse_spec(_base() | {campo: valor})


def test_tipo_de_extracao_invalido() -> None:
    dados = _base()
    dados["extract"]["type"] = "css"
    with pytest.raises(SpecError, match="extract.type"):
        parse_spec(dados)


def test_raiz_nao_mapeamento(tmp_path: Path) -> None:
    arq = tmp_path / "s.yaml"
    arq.write_text("- a\n- b\n", encoding="utf-8")
    with pytest.raises(SpecError, match="mapeamento"):
        load_spec(arq)


def test_yaml_malformado_e_arquivo_ausente(tmp_path: Path) -> None:
    ruim = tmp_path / "ruim.yaml"
    ruim.write_text("a: [1, 2\n", encoding="utf-8")
    with pytest.raises(SpecError, match="YAML malformado"):
        load_spec(ruim)
    with pytest.raises(SpecError, match="não foi possível ler"):
        load_spec(tmp_path / "nao-existe.yaml")
