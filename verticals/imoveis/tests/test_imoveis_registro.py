"""Registro da vertical de imóveis (D104 item 7): ``nome``, ``pasta_specs`` e ``fontes``.

É o que a plataforma lê para sincronizar o catálogo (D101 item 3): cada fonte listada precisa
existir na pasta de specs, carregar e declarar a mesma vertical do ``vertical.yaml``.
"""

from __future__ import annotations

from importlib.metadata import entry_points

import scraper_imoveis
from scraper_engine import VerticalRegistrada, descobrir_vertical, load_spec, load_vertical
from scraper_imoveis import VERTICAL


def test_registro_tem_nome_pasta_de_specs_e_fontes() -> None:
    assert isinstance(VERTICAL, VerticalRegistrada)
    assert VERTICAL.nome == "Imóveis"
    assert VERTICAL.fontes == ("olx-imoveis.yaml",)
    assert VERTICAL.pasta_specs is not None
    assert VERTICAL.pasta_specs.is_dir()
    assert VERTICAL.pasta_specs.parent == VERTICAL.vertical_yaml.parent  # dentro do pacote


def test_cada_fonte_registrada_existe_carrega_e_e_da_vertical() -> None:
    assert VERTICAL.pasta_specs is not None
    schema = load_vertical(VERTICAL.vertical_yaml)
    assert schema.vertical == "imoveis"
    for arquivo in VERTICAL.fontes:
        caminho = VERTICAL.pasta_specs / arquivo
        assert caminho.is_file(), caminho
        spec = load_spec(caminho)
        assert spec.vertical == schema.vertical
    slugs = [load_spec(VERTICAL.pasta_specs / a).source for a in VERTICAL.fontes]
    assert slugs == ["olx-imoveis"]


def test_todo_yaml_da_pasta_de_specs_esta_registrado() -> None:
    assert VERTICAL.pasta_specs is not None
    na_pasta = sorted(p.name for p in VERTICAL.pasta_specs.glob("*.yaml"))
    assert na_pasta == sorted(VERTICAL.fontes)


def test_entry_point_entrega_o_mesmo_registro() -> None:
    (ep,) = entry_points(group="scraper_engine.verticais", name="imoveis")
    assert ep.value == "scraper_imoveis:VERTICAL"
    assert descobrir_vertical("imoveis") is scraper_imoveis.VERTICAL
