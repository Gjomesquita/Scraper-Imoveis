"""Sumiço derivado por consulta (D98): janela, desfecho, hash e escopo por monitoramento."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import pytest
from scraper_platform.store import (
    FonteCatalogo,
    OpcoesMonitoramento,
    ResumoVerificacao,
    VerticalCatalogo,
    atualizar_monitoramento,
    listar_sumidos,
    marcar_exclusao,
    sincronizar_catalogo,
)

T0 = datetime(2026, 12, 7, 12, 0, 0, tzinfo=UTC)
Rodar = Callable[..., ResumoVerificacao]
FabricaItem = Callable[..., dict[str, Any]]


def _codigos(conn: sqlite3.Connection, mon: int, n: int | None = None) -> list[str]:
    return sorted(s.codigo_na_fonte for s in listar_sumidos(conn, mon, n))


def _sincroniza(conn: sqlite3.Connection, *, spec_hash: str, schema_hash: str) -> None:
    sincronizar_catalogo(
        conn,
        VerticalCatalogo("imoveis", "Imóveis", 1, schema_hash),
        [
            FonteCatalogo(
                "olx-imoveis",
                "OLX Imóveis",
                "www.olx.com.br",
                "https://www.olx.com.br",
                "olx-imoveis.yaml",
                spec_hash,
            )
        ],
        agora=T0,
    )


def test_sumiu_apos_n_verificacoes_ok_completas_sem_o_anuncio(
    conn: sqlite3.Connection, mon: int, rodar: Rodar, item: FabricaItem
) -> None:
    rodar([item("A"), item("B")], minutos=0)
    for i in (1, 2):
        rodar([item("A")], minutos=60 * i)
        assert _codigos(conn, mon, 3) == []
    rodar([item("A")], minutos=180)
    sumidos = listar_sumidos(conn, mon, 3)
    assert [(s.codigo_na_fonte, s.ausencias, s.fonte_slug) for s in sumidos] == [
        ("B", 3, "olx-imoveis")
    ]
    assert _codigos(conn, mon, 2) == ["B"]  # n menor pega antes
    assert _codigos(conn, mon, 4) == []


def test_n_padrao_vem_de_opcoes_sumico_apos(
    conn: sqlite3.Connection, mon: int, rodar: Rodar, item: FabricaItem
) -> None:
    rodar([item("A"), item("B")], minutos=0)
    rodar([item("A")], minutos=60)
    rodar([item("A")], minutos=120)
    assert _codigos(conn, mon) == []  # padrão 3
    atualizar_monitoramento(conn, mon, agora=T0, opcoes=OpcoesMonitoramento(sumico_apos=2))
    assert _codigos(conn, mon) == ["B"]
    with pytest.raises(ValueError, match="pelo menos 1"):
        listar_sumidos(conn, mon, 0)
    with pytest.raises(LookupError):
        listar_sumidos(conn, 9999)


def test_anuncio_que_volta_deixa_de_ser_sumido(
    conn: sqlite3.Connection, mon: int, rodar: Rodar, item: FabricaItem
) -> None:
    rodar([item("A"), item("B")], minutos=0)
    for i in (1, 2, 3):
        rodar([item("A")], minutos=60 * i)
    assert _codigos(conn, mon, 3) == ["B"]
    rodar([item("A"), item("B")], minutos=240)
    assert _codigos(conn, mon, 1) == []


def test_falha_parcial_e_pulada_nunca_marcam_sumido(
    conn: sqlite3.Connection, mon: int, rodar: Rodar, item: FabricaItem
) -> None:
    rodar([item("A"), item("B")], minutos=0)
    rodar([], minutos=60, outcome="failed", stop_reason="error")
    rodar([item("A")], minutos=120, outcome="partial", stop_reason="error")
    rodar([], minutos=180, outcome="skipped_breaker", stop_reason="breaker")
    rodar([], minutos=240, outcome="skipped_budget", stop_reason="budget")
    assert _codigos(conn, mon, 1) == []
    rodar([item("A")], minutos=300)
    rodar([item("A")], minutos=360)
    assert _codigos(conn, mon, 3) == []  # só 2 verificações ok completas
    rodar([item("A")], minutos=420)
    assert _codigos(conn, mon, 3) == ["B"]


def test_busca_que_parou_em_max_pages_nao_conta_como_ausencia(
    conn: sqlite3.Connection, mon: int, rodar: Rodar, item: FabricaItem
) -> None:
    rodar([item("A"), item("B")], minutos=0)
    for i in (1, 2, 3, 4):
        rodar([item("A")], minutos=60 * i, stop_reason="max_pages")
    assert _codigos(conn, mon, 1) == []
    rodar([item("A")], minutos=300)  # uma completa
    assert _codigos(conn, mon, 1) == ["B"]
    assert _codigos(conn, mon, 2) == []


def test_ok_empty_filtered_nao_conta_quando_a_anterior_tinha_itens(
    conn: sqlite3.Connection, mon: int, rodar: Rodar, item: FabricaItem
) -> None:
    rodar([item("A")], minutos=0)
    rodar([], minutos=60, outcome="ok_empty_filtered")
    assert _codigos(conn, mon, 1) == []  # pode ser mudança de formato da fonte zerando o filtro


def test_ok_empty_verified_conta_como_ausencia(
    conn: sqlite3.Connection, mon: int, rodar: Rodar, item: FabricaItem
) -> None:
    rodar([item("A")], minutos=0)
    rodar([], minutos=60, outcome="ok_empty_verified")
    assert _codigos(conn, mon, 1) == ["A"]


def test_ok_empty_filtered_repetido_nunca_vira_ausencia(
    conn: sqlite3.Connection, mon: int, rodar: Rodar, item: FabricaItem
) -> None:
    """D104 item 3: ``ok_empty_filtered`` nunca conta, nem em sequência, nem depois de vazia."""
    rodar([item("A")], minutos=0)
    for i in range(1, 6):
        rodar([], minutos=60 * i, outcome="ok_empty_filtered")
        assert _codigos(conn, mon, 1) == []
    rodar([], minutos=360, outcome="ok_empty_verified")  # vazio de verdade conta
    assert _codigos(conn, mon, 1) == ["A"]
    rodar([], minutos=420, outcome="ok_empty_filtered")
    assert [s.ausencias for s in listar_sumidos(conn, mon, 1)] == [1]
    cobertura = conn.execute(
        "SELECT json_extract(estatisticas_json, '$.cobertura_completa.\"olx-imoveis\"')"
        " FROM verificacao ORDER BY id DESC LIMIT 1"
    ).fetchone()[0]
    assert cobertura == 0


def test_mudanca_de_spec_hash_ou_schema_hash_zera_a_contagem(
    conn: sqlite3.Connection, mon: int, rodar: Rodar, item: FabricaItem
) -> None:
    rodar([item("A"), item("B")], minutos=0)
    rodar([item("A")], minutos=60)
    rodar([item("A")], minutos=120)
    assert _codigos(conn, mon, 2) == ["B"]
    _sincroniza(conn, spec_hash="e" * 64, schema_hash="a" * 64)  # a spec da fonte mudou
    assert _codigos(conn, mon, 1) == []
    rodar([item("A")], minutos=180)
    assert _codigos(conn, mon, 2) == []
    rodar([item("A")], minutos=240)
    assert _codigos(conn, mon, 2) == ["B"]
    _sincroniza(conn, spec_hash="e" * 64, schema_hash="f" * 64)  # agora o schema da vertical
    assert _codigos(conn, mon, 1) == []
    rodar([item("A")], minutos=300)
    assert _codigos(conn, mon, 1) == ["B"]


def test_anuncio_excluido_nao_aparece_como_sumido(
    conn: sqlite3.Connection, mon: int, rodar: Rodar, item: FabricaItem
) -> None:
    rodar([item("A"), item("B")], minutos=0)
    rodar([item("A")], minutos=60)
    anuncio = conn.execute("SELECT id FROM anuncio WHERE codigo_na_fonte = 'B'").fetchone()[0]
    assert _codigos(conn, mon, 1) == ["B"]
    marcar_exclusao(conn, mon, anuncio, True, agora=T0, motivo="encerrado")
    assert _codigos(conn, mon, 1) == []


def test_sumico_e_por_monitoramento(
    conn: sqlite3.Connection, mon: int, mon2: int, rodar: Rodar, item: FabricaItem
) -> None:
    rodar([item("A"), item("B")], minutos=0)
    rodar([item("A"), item("B")], minutos=1, monitoramento=mon2)
    rodar([item("A")], minutos=60)
    assert _codigos(conn, mon, 1) == ["B"]
    assert _codigos(conn, mon2, 1) == []  # o outro monitoramento ainda vê o B
    assert _codigos(conn, mon, 1) == ["B"]


def test_com_varias_fontes_so_a_fonte_com_busca_completa_conta(
    conn: sqlite3.Connection, mon: int, rodar: Rodar, item: FabricaItem
) -> None:
    from scraper_platform.store import ResultadoFonte

    def rodada(minutos: int, parada_b: str) -> None:
        rodar(
            minutos=minutos,
            resultados=[
                ResultadoFonte("olx-imoveis", "ok", "completed", {}, [item("A")]),
                ResultadoFonte("outra-fonte", "ok", parada_b, {}, [item("C", fonte="outra-fonte")]),
            ],
        )

    rodar(
        minutos=0,
        resultados=[
            ResultadoFonte("olx-imoveis", "ok", "completed", {}, [item("A"), item("B")]),
            ResultadoFonte(
                "outra-fonte",
                "ok",
                "completed",
                {},
                [item("C", fonte="outra-fonte"), item("D", fonte="outra-fonte")],
            ),
        ],
    )
    rodada(60, "max_pages")
    # B some na fonte completa; D some na fonte que só varreu a janela
    assert _codigos(conn, mon, 1) == ["B"]
    rodada(120, "completed")
    assert _codigos(conn, mon, 1) == ["B", "D"]
    assert _codigos(conn, mon, 2) == ["B"]


def test_com_uma_fonte_falhando_a_verificacao_nao_e_ok_e_ninguem_some(
    conn: sqlite3.Connection, mon: int, rodar: Rodar, item: FabricaItem
) -> None:
    from scraper_platform.store import ResultadoFonte

    rodar([item("A"), item("B")], minutos=0)
    rodar(
        minutos=60,
        resultados=[
            ResultadoFonte("olx-imoveis", "ok", "completed", {}, [item("A")]),
            ResultadoFonte("outra-fonte", "failed", "error", {}, []),
        ],
    )
    assert _codigos(conn, mon, 1) == []  # D38: status parcial/falha não conta
