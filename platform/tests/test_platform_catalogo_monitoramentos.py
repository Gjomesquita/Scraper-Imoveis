"""Catálogo e monitoramentos: sincronização, validação das opções e cascatas."""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime

import pytest
from scraper_platform.store import (
    FonteCatalogo,
    NovoMonitoramento,
    OpcoesMonitoramento,
    TipoImovelCatalogo,
    VerticalCatalogo,
    atualizar_monitoramento,
    criar_monitoramento,
    definir_fontes,
    excluir_monitoramento,
    fontes_do_monitoramento,
    listar_monitoramentos,
    obter_monitoramento,
    sincronizar_catalogo,
)

T0 = datetime(2026, 12, 7, 12, 0, 0, tzinfo=UTC)
T1 = datetime(2026, 12, 8, 12, 0, 0, tzinfo=UTC)
H1, H2, H3 = "1" * 64, "2" * 64, "3" * 64


def _vertical(h: str = H1) -> VerticalCatalogo:
    return VerticalCatalogo("imoveis", "Imóveis", 1, h)


def _fonte(slug: str = "olx-imoveis", h: str = H3, host: str = "www.olx.com.br") -> FonteCatalogo:
    return FonteCatalogo(slug, slug.upper(), host, f"https://{host}", f"{slug}.yaml", h)


def test_sincronizar_catalogo_cria_e_e_idempotente(conn: sqlite3.Connection) -> None:
    r1 = sincronizar_catalogo(
        conn,
        _vertical(),
        [_fonte()],
        [TipoImovelCatalogo("galpao", "Galpão")],
        agora=T0,
    )
    assert r1.vertical_alterada is True
    assert r1.fontes_alteradas == ["olx-imoveis"]
    r2 = sincronizar_catalogo(conn, _vertical(), [_fonte()], agora=T1)
    assert r2.vertical_alterada is False
    assert r2.fontes_alteradas == []
    assert r2.fonte_ids == r1.fonte_ids
    assert conn.execute("SELECT COUNT(*) FROM vertical").fetchone()[0] == 1
    assert conn.execute("SELECT COUNT(*) FROM dominio").fetchone()[0] == 1
    assert conn.execute("SELECT COUNT(*) FROM tipo_imovel").fetchone()[0] == 6
    # vertical sem mudança não mexe em atualizado_em
    assert (
        conn.execute("SELECT atualizado_em FROM vertical").fetchone()[0] == "2026-12-07T12:00:00Z"
    )


def test_mudanca_de_hash_atualiza_a_linha_e_e_reportada(conn: sqlite3.Connection) -> None:
    sincronizar_catalogo(conn, _vertical(H1), [_fonte(h=H3)], agora=T0)
    r = sincronizar_catalogo(conn, _vertical(H2), [_fonte(h=H1)], agora=T1)
    assert r.vertical_alterada is True
    assert r.fontes_alteradas == ["olx-imoveis"]
    assert conn.execute("SELECT schema_hash, atualizado_em FROM vertical").fetchone()[:] == (
        H2,
        "2026-12-08T12:00:00Z",
    )
    assert conn.execute("SELECT spec_hash FROM fonte").fetchone()[0] == H1


def test_duas_fontes_do_mesmo_dominio_dividem_a_linha_de_dominio(conn: sqlite3.Connection) -> None:
    sincronizar_catalogo(conn, _vertical(), [_fonte("a"), _fonte("b")], agora=T0)
    assert conn.execute("SELECT COUNT(*) FROM dominio").fetchone()[0] == 1


def test_dado_invalido_no_catalogo_desfaz_a_sincronizacao(conn: sqlite3.Connection) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        sincronizar_catalogo(conn, _vertical(), [_fonte(), _fonte("Slug Ruim")], agora=T0)
    assert conn.execute("SELECT COUNT(*) FROM vertical").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM fonte").fetchone()[0] == 0


def test_criar_monitoramento_guarda_parametros_sem_nulos_e_opcoes_padrao(
    conn: sqlite3.Connection, catalogo: dict[str, int]
) -> None:
    mid = criar_monitoramento(
        conn,
        NovoMonitoramento(
            "imoveis",
            "Santos",
            60,
            {
                "cidades": [{"uf": "SP", "nome": "Santos"}],
                "bairro": None,
                "tipos": ["casa", None],
                "faixa": {"a": 1, "b": None},
            },
        ),
        agora=T0,
    )
    m = obter_monitoramento(conn, mid)
    assert m is not None
    assert m.parametros == {
        "cidades": [{"uf": "SP", "nome": "Santos"}],
        "tipos": ["casa"],
        "faixa": {"a": 1},
    }
    assert m.opcoes == OpcoesMonitoramento(queda_min_cent=100, sumico_apos=3)
    assert json.loads(conn.execute("SELECT opcoes_json FROM monitoramento").fetchone()[0]) == {
        "queda_min_cent": 100,
        "sumico_apos": 3,
    }
    assert (m.estado, m.notificar, m.vertical_slug) == ("ativo", True, "imoveis")
    assert [x.id for x in listar_monitoramentos(conn)] == [mid]
    assert listar_monitoramentos(conn, estado="pausado") == []


@pytest.mark.parametrize(
    "opcoes",
    [
        {"queda_min_cent": 0},
        {"sumico_apos": 0},
        {"sumico_apos": True},
        {"sumico_apos": "3"},
        {"outra": 1},
    ],
)
def test_opcoes_invalidas_sao_recusadas(opcoes: dict[str, object]) -> None:
    with pytest.raises((ValueError, TypeError)):
        OpcoesMonitoramento.de_json(opcoes)  # type: ignore[arg-type]


def test_parametros_nao_serializaveis_sao_recusados(
    conn: sqlite3.Connection, catalogo: dict[str, int]
) -> None:
    with pytest.raises(ValueError, match="JSON"):
        criar_monitoramento(
            conn, NovoMonitoramento("imoveis", "x", 60, {"obj": object()}), agora=T0
        )
    assert conn.execute("SELECT COUNT(*) FROM monitoramento").fetchone()[0] == 0


def test_diario_exige_hora_e_vertical_inexistente_e_recusada(
    conn: sqlite3.Connection, catalogo: dict[str, int]
) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        criar_monitoramento(conn, NovoMonitoramento("imoveis", "x", 1440, {}), agora=T0)
    assert criar_monitoramento(
        conn, NovoMonitoramento("imoveis", "x", 1440, {}, hora_diario_min=480), agora=T0
    )
    with pytest.raises(LookupError):
        criar_monitoramento(conn, NovoMonitoramento("veiculos", "x", 60, {}), agora=T0)


def test_fontes_escolhidas_e_regra_de_vertical_i10(
    conn: sqlite3.Connection, catalogo: dict[str, int]
) -> None:
    sincronizar_catalogo(
        conn,
        VerticalCatalogo("veiculos", "Veículos", 1, H2),
        [_fonte("fonte-carros", host="carros.example.com")],
        agora=T0,
    )
    mid = criar_monitoramento(conn, NovoMonitoramento("imoveis", "x", 60, {}), agora=T0)
    assert fontes_do_monitoramento(conn, mid) == [
        "olx-imoveis",
        "outra-fonte",
    ]  # sem linhas = todas
    definir_fontes(conn, mid, ["outra-fonte"], agora=T1)
    assert fontes_do_monitoramento(conn, mid) == ["outra-fonte"]
    with pytest.raises(sqlite3.IntegrityError, match="outra vertical"):
        definir_fontes(conn, mid, ["fonte-carros"], agora=T1)
    assert fontes_do_monitoramento(conn, mid) == ["outra-fonte"]  # a troca foi desfeita
    with pytest.raises(LookupError):
        definir_fontes(conn, mid, ["nao-existe"], agora=T1)
    definir_fontes(conn, mid, [], agora=T1)
    assert fontes_do_monitoramento(conn, mid) == ["olx-imoveis", "outra-fonte"]


def test_criar_com_fonte_invalida_nao_deixa_monitoramento_pela_metade(
    conn: sqlite3.Connection, catalogo: dict[str, int]
) -> None:
    with pytest.raises(LookupError):
        criar_monitoramento(
            conn, NovoMonitoramento("imoveis", "x", 60, {}, fontes=["nao-existe"]), agora=T0
        )
    assert conn.execute("SELECT COUNT(*) FROM monitoramento").fetchone()[0] == 0


def test_atualizar_e_excluir_monitoramento(conn: sqlite3.Connection, mon: int) -> None:
    atualizar_monitoramento(
        conn,
        mon,
        agora=T1,
        titulo="Novo título",
        estado="pausado",
        notificar=False,
        parametros={"cidades": [{"uf": "SP", "nome": "Guarujá"}], "x": None},
        opcoes=OpcoesMonitoramento(queda_min_cent=5000, sumico_apos=2),
    )
    m = obter_monitoramento(conn, mon)
    assert m is not None
    assert (m.titulo, m.estado, m.notificar) == ("Novo título", "pausado", False)
    assert m.parametros == {"cidades": [{"uf": "SP", "nome": "Guarujá"}]}
    assert m.opcoes.sumico_apos == 2
    assert m.atualizado_em == "2026-12-08T12:00:00Z"
    with pytest.raises(ValueError, match="estado"):
        atualizar_monitoramento(conn, mon, agora=T1, estado="inexistente")
    with pytest.raises(LookupError):
        atualizar_monitoramento(conn, 9999, agora=T1, titulo="x")
    assert excluir_monitoramento(conn, mon) is True
    assert excluir_monitoramento(conn, mon) is False
    assert obter_monitoramento(conn, mon) is None
