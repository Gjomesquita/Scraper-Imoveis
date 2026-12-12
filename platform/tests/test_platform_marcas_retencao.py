"""Favorito e exclusão escopados, cascatas (``ON DELETE CASCADE``) e retenção."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from scraper_platform.store import (
    ResumoVerificacao,
    aplicar_retencao,
    excluir_monitoramento,
    listar_eventos,
    listar_eventos_para_notificar,
    listar_presencas,
    marcar_eventos_vistos,
    marcar_exclusao,
    marcar_favorito,
    marcar_notificados,
    reter_anuncios,
    reter_eventos_vistos,
    reter_requisicao_log,
)
from scraper_platform.tempo import iso_z

T0 = datetime(2026, 12, 7, 12, 0, 0, tzinfo=UTC)
Rodar = Callable[..., ResumoVerificacao]
FabricaItem = Callable[..., dict[str, Any]]


def _n(conn: sqlite3.Connection, tabela: str) -> int:
    return int(conn.execute(f"SELECT COUNT(*) FROM {tabela}").fetchone()[0])  # noqa: S608


def _log(conn: sqlite3.Connection, fonte: str, *instantes: str) -> None:
    """Linhas de ``requisicao_log`` como o ``HealthStore`` da plataforma as grava (D109)."""
    for em in instantes:
        conn.execute(
            "INSERT INTO requisicao_log (em, fonte_id, status_http, tipo, tentativa)"
            " VALUES (?, (SELECT id FROM fonte WHERE slug = ?), 200, 'ok', 1)",
            (em, fonte),
        )


def _anuncio(conn: sqlite3.Connection, codigo: str) -> int:
    return int(
        conn.execute("SELECT id FROM anuncio WHERE codigo_na_fonte = ?", (codigo,)).fetchone()[0]
    )


def _lista(conn: sqlite3.Connection, mon: int) -> dict[str, dict[str, Any]]:
    return {p["codigo_na_fonte"]: p for p in listar_presencas(conn, mon, incluir_excluidos=True)}


# ------------------------------------------------------------------------- marcas


def test_favorito_e_escopado_por_monitoramento(
    conn: sqlite3.Connection, mon: int, mon2: int, rodar: Rodar, item: FabricaItem
) -> None:
    rodar([item("1")], minutos=0)
    rodar([item("1")], minutos=1, monitoramento=mon2)
    marcar_favorito(conn, mon, _anuncio(conn, "1"), True, agora=T0)
    assert _lista(conn, mon)["1"]["favorito"] == 1
    assert _lista(conn, mon2)["1"]["favorito"] == 0
    marca = conn.execute("SELECT * FROM marca_anuncio").fetchone()
    assert marca["favorito_em"] == "2026-12-07T12:00:00Z"
    marcar_favorito(conn, mon, _anuncio(conn, "1"), False, agora=T0)
    assert _n(conn, "marca_anuncio") == 0  # a linha só existe se houver marcação


def test_exclusao_e_escopada_e_exige_motivo(
    conn: sqlite3.Connection, mon: int, mon2: int, rodar: Rodar, item: FabricaItem
) -> None:
    rodar([item("1"), item("2")], minutos=0)
    rodar([item("1"), item("2")], minutos=1, monitoramento=mon2)
    a = _anuncio(conn, "1")
    with pytest.raises(ValueError, match="motivo"):
        marcar_exclusao(conn, mon, a, True, agora=T0)
    with pytest.raises(ValueError, match="motivo"):
        marcar_exclusao(conn, mon, a, True, agora=T0, motivo="outro")
    marcar_exclusao(conn, mon, a, True, agora=T0, motivo="descartado")
    assert [p["codigo_na_fonte"] for p in listar_presencas(conn, mon)] == ["2"]
    assert sorted(p["codigo_na_fonte"] for p in listar_presencas(conn, mon2)) == ["1", "2"]
    assert _lista(conn, mon)["1"]["motivo_exclusao"] == "descartado"
    marcar_exclusao(conn, mon, a, False, agora=T0)
    assert sorted(p["codigo_na_fonte"] for p in listar_presencas(conn, mon)) == ["1", "2"]
    assert _n(conn, "marca_anuncio") == 0


def test_favorito_e_exclusao_convivem_na_mesma_linha(
    conn: sqlite3.Connection, mon: int, rodar: Rodar, item: FabricaItem
) -> None:
    rodar([item("1")], minutos=0)
    a = _anuncio(conn, "1")
    marcar_favorito(conn, mon, a, True, agora=T0)
    marcar_exclusao(conn, mon, a, True, agora=T0, motivo="encerrado")
    marcar_exclusao(conn, mon, a, False, agora=T0)
    linha = conn.execute("SELECT * FROM marca_anuncio").fetchone()
    assert (linha["favorito"], linha["excluido"], linha["motivo_exclusao"]) == (1, 0, None)
    assert _n(conn, "marca_anuncio") == 1


def test_marcar_anuncio_que_o_monitoramento_nunca_viu_e_recusado(
    conn: sqlite3.Connection, mon: int, mon2: int, rodar: Rodar, item: FabricaItem
) -> None:
    rodar([item("1")], minutos=0)
    with pytest.raises(LookupError):
        marcar_favorito(conn, mon2, _anuncio(conn, "1"), True, agora=T0)
    with pytest.raises(LookupError):
        marcar_exclusao(conn, mon2, _anuncio(conn, "1"), True, agora=T0, motivo="encerrado")


# ------------------------------------------------------------------------- eventos


def test_eventos_vistos_e_notificados(
    conn: sqlite3.Connection, mon: int, rodar: Rodar, item: FabricaItem
) -> None:
    rodar([item("1")], minutos=0)
    rodar([item("1"), item("2"), item("3")], minutos=60)
    assert len(listar_eventos(conn, mon, so_nao_vistos=True)) == 2
    fila = listar_eventos_para_notificar(conn, mon)
    assert marcar_notificados(conn, [e["id"] for e in fila], agora=T0) == 2
    assert marcar_notificados(conn, [e["id"] for e in fila], agora=T0) == 0
    assert listar_eventos_para_notificar(conn, mon) == []
    assert marcar_eventos_vistos(conn, mon, agora=T0) == 2
    assert listar_eventos(conn, mon, so_nao_vistos=True) == []
    assert len(listar_eventos(conn, mon)) == 2


# ------------------------------------------------------------------------- cascatas


def test_apagar_monitoramento_leva_o_que_e_dele_e_preserva_o_global(
    conn: sqlite3.Connection, mon: int, mon2: int, rodar: Rodar, item: FabricaItem
) -> None:
    rodar([item("1")], minutos=0)
    rodar([item("1"), item("2")], minutos=60)
    rodar([item("1")], minutos=1, monitoramento=mon2)
    marcar_favorito(conn, mon, _anuncio(conn, "1"), True, agora=T0)
    assert excluir_monitoramento(conn, mon)
    assert (
        conn.execute(
            "SELECT COUNT(*) FROM verificacao WHERE monitoramento_id = ?", (mon,)
        ).fetchone()[0]
        == 0
    )
    for tabela in ("presenca", "marca_anuncio", "evento"):
        assert (
            conn.execute(
                f"SELECT COUNT(*) FROM {tabela} WHERE monitoramento_id = ?",  # noqa: S608
                (mon,),
            ).fetchone()[0]
            == 0
        )
    assert _n(conn, "anuncio") == 2 and _n(conn, "oferta") == 2  # globais: saem pela retenção
    assert conn.execute("SELECT COUNT(*) FROM presenca").fetchone()[0] == 1  # a do monitoramento 2
    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []


def test_apagar_anuncio_leva_oferta_presenca_marca_e_evento(
    conn: sqlite3.Connection, mon: int, rodar: Rodar, item: FabricaItem
) -> None:
    rodar([item("1")], minutos=0)
    rodar([item("1", preco_aluguel_cent=200000), item("2")], minutos=60)
    a = _anuncio(conn, "1")
    marcar_favorito(conn, mon, a, True, agora=T0)
    assert _n(conn, "evento") == 2
    conn.execute("DELETE FROM anuncio WHERE id = ?", (a,))
    assert _n(conn, "oferta") == 1
    assert _n(conn, "presenca") == 1
    assert _n(conn, "marca_anuncio") == 0
    assert _n(conn, "evento") == 1
    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []


def test_apagar_verificacao_solta_a_oferta_e_apaga_o_evento_mas_presenca_sobrevive(
    conn: sqlite3.Connection, mon: int, rodar: Rodar, item: FabricaItem
) -> None:
    rodar([item("1")], minutos=0)
    r = rodar([item("1", preco_aluguel_cent=200000), item("2")], minutos=60)
    conn.execute("DELETE FROM verificacao WHERE id = ?", (r.verificacao_id,))
    assert _n(conn, "evento") == 0
    assert (
        conn.execute("SELECT COUNT(*) FROM oferta WHERE verificacao_id IS NULL").fetchone()[0] == 2
    )
    assert _n(conn, "presenca") == 2  # sem FK em ultima_verificacao_id, de propósito
    assert (
        conn.execute(
            "SELECT COUNT(*) FROM presenca WHERE primeira_verificacao_id IS NULL"
        ).fetchone()[0]
        == 1
    )


def test_apagar_fonte_sem_anuncios_leva_saude_e_log(
    conn: sqlite3.Connection, catalogo: dict[str, int], mon: int, rodar: Rodar
) -> None:
    rodar([], minutos=0, fonte="outra-fonte")
    _log(conn, "outra-fonte", iso_z(T0))
    assert _n(conn, "fonte_saude") == 1 and _n(conn, "requisicao_log") == 1
    conn.execute("DELETE FROM fonte WHERE slug = 'outra-fonte'")
    assert _n(conn, "fonte_saude") == 0 and _n(conn, "requisicao_log") == 0


def test_fonte_com_anuncios_nao_pode_ser_apagada(
    conn: sqlite3.Connection, mon: int, rodar: Rodar, item: FabricaItem
) -> None:
    rodar([item("1")], minutos=0)
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("DELETE FROM fonte WHERE slug = 'olx-imoveis'")


# ------------------------------------------------------------------------- retenção


def _dias_atras(dias: int) -> str:
    return iso_z(T0 - timedelta(days=dias))


def test_retencao_de_anuncios_apaga_antigos_sem_favorito_e_leva_dependentes(
    conn: sqlite3.Connection, mon: int, mon2: int, rodar: Rodar, item: FabricaItem
) -> None:
    antigo = _dias_atras(400)
    rodar(
        [item(c, coletado_em=antigo) for c in ("velho", "favorito", "favorito-no-outro")]
        + [
            item("recente", coletado_em=_dias_atras(10)),
            item("no-limite", coletado_em=_dias_atras(365)),
        ],
        minutos=0,
    )
    rodar([item("favorito-no-outro", coletado_em=antigo)], minutos=1, monitoramento=mon2)
    marcar_favorito(conn, mon, _anuncio(conn, "favorito"), True, agora=T0)
    marcar_favorito(conn, mon2, _anuncio(conn, "favorito-no-outro"), True, agora=T0)
    assert reter_anuncios(conn, agora=T0) == 1
    restantes = {r[0] for r in conn.execute("SELECT codigo_na_fonte FROM anuncio")}
    assert restantes == {"favorito", "favorito-no-outro", "recente", "no-limite"}
    assert _n(conn, "oferta") == 4  # as do "velho" caíram em cascata
    assert _n(conn, "presenca") == 5
    assert reter_anuncios(conn, agora=T0) == 0
    assert reter_anuncios(conn, agora=T0, dias=5) == 2  # prazo parametrizável; favoritos ficam
    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []


def test_retencao_de_eventos_so_apaga_vistos_antigos(
    conn: sqlite3.Connection, mon: int, rodar: Rodar, item: FabricaItem
) -> None:
    rodar([item("1")], minutos=0)
    rodar([item("1"), item("2")], minutos=60)
    marcar_eventos_vistos(conn, mon, agora=T0 - timedelta(days=100))
    rodar([item("1"), item("2"), item("3")], minutos=120)
    marcar_eventos_vistos(conn, mon, agora=T0 - timedelta(days=10))
    rodar([item("1"), item("2"), item("3"), item("4")], minutos=180)  # este fica sem ver
    assert _n(conn, "evento") == 3
    assert reter_eventos_vistos(conn, agora=T0) == 1
    assert sorted(e["codigo_na_fonte"] for e in listar_eventos(conn, mon)) == ["3", "4"]
    assert reter_eventos_vistos(conn, agora=T0) == 0


def test_retencao_do_log_de_requisicoes(conn: sqlite3.Connection, mon: int) -> None:
    _log(conn, "olx-imoveis", _dias_atras(40), _dias_atras(31), _dias_atras(29), iso_z(T0))
    assert reter_requisicao_log(conn, agora=T0) == 2
    assert _n(conn, "requisicao_log") == 2


def test_aplicar_retencao_junta_as_tres_e_nao_poda_verificacao(
    conn: sqlite3.Connection, mon: int, rodar: Rodar, item: FabricaItem
) -> None:
    rodar([item("velho", coletado_em=_dias_atras(500))], minutos=0)
    resultado = aplicar_retencao(conn, agora=T0)
    assert (resultado.anuncios, resultado.eventos, resultado.requisicoes) == (1, 0, 0)
    assert _n(conn, "verificacao") == 1  # D103/S3 6.4: sem poda no MVP
