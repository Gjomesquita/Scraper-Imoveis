"""Descoberta de verticais por entry point (D55) com a vertical de brinquedo."""

from importlib.metadata import EntryPoint
from pathlib import Path

import pytest
from scraper_engine import (
    GRUPO_VERTICAIS,
    SpecError,
    VerticalError,
    VerticalRegistrada,
    descobrir_vertical,
    load_vertical,
)

TOY = Path(__file__).parent / "fixtures" / "toy"


def _ep(nome: str, valor: str) -> EntryPoint:
    return EntryPoint(name=nome, value=valor, group=GRUPO_VERTICAIS)


@pytest.fixture
def toy_importavel(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.syspath_prepend(str(TOY))


def test_grupo_e_o_da_d55() -> None:
    assert GRUPO_VERTICAIS == "scraper_engine.verticais"


@pytest.mark.usefixtures("toy_importavel")
def test_descobre_a_vertical_de_brinquedo_pelo_nome() -> None:
    reg = descobrir_vertical(
        "livros",
        [_ep("outra", "nao_existe:X"), _ep("livros", "livros_brinquedo:VERTICAL")],
    )
    assert isinstance(reg, VerticalRegistrada)
    assert load_vertical(reg.vertical_yaml).vertical == "livros"
    assert [p.__name__ for p in reg.posprocessadores] == ["centavos_por_pagina", "filtrar_autor"]


def test_vertical_nao_instalada() -> None:
    with pytest.raises(VerticalError, match="não instalada"):
        descobrir_vertical("livros", [_ep("outra", "x:Y")])


def test_sem_injecao_usa_os_entry_points_instalados() -> None:
    with pytest.raises(VerticalError, match="não instalada"):
        descobrir_vertical("vertical-que-ninguem-registra")


def test_nome_registrado_com_valores_diferentes_e_ambiguo() -> None:
    with pytest.raises(VerticalError, match="mais de uma vez"):
        descobrir_vertical("livros", [_ep("livros", "a:X"), _ep("livros", "b:X")])


def test_falha_ao_importar_vira_vertical_error() -> None:
    with pytest.raises(VerticalError, match="ModuleNotFoundError"):
        descobrir_vertical("livros", [_ep("livros", "modulo_que_nao_existe_xyz:V")])


@pytest.mark.usefixtures("toy_importavel")
def test_objeto_registrado_precisa_ser_vertical_registrada() -> None:
    with pytest.raises(VerticalError, match="esperado VerticalRegistrada"):
        descobrir_vertical("livros", [_ep("livros", "livros_brinquedo:filtrar_autor")])


def test_vertical_registrada_normaliza_tipos() -> None:
    reg = VerticalRegistrada(vertical_yaml=str(TOY / "livros.vertical.yaml"), posprocessadores=[])  # type: ignore[arg-type]
    assert reg.vertical_yaml == TOY / "livros.vertical.yaml"
    assert reg.posprocessadores == ()
    with pytest.raises(SpecError):
        load_vertical(TOY / "nao_existe.vertical.yaml")
