"""Itens reais das fixtures da OLX (``expected_imoveis.jsonl``) lidos como DADOS.

Nenhum código da vertical é importado: só o formato do item (D51/D52) atravessa a fronteira.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from scraper_platform.store import ResultadoFonte, ResumoVerificacao, registrar_verificacao
from scraper_platform.tempo import iso_z

T0 = datetime(2026, 12, 7, 12, 0, 0, tzinfo=UTC)
PASTA = Path(__file__).resolve().parents[2] / "verticals/imoveis/tests/fixtures/olx"
ARQUIVOS = sorted(PASTA.glob("*/expected_imoveis.jsonl"))
Rodar = Callable[..., ResumoVerificacao]


def _itens(arquivo: Path) -> list[dict[str, Any]]:
    return [
        json.loads(linha) for linha in arquivo.read_text(encoding="utf-8").splitlines() if linha
    ]


@pytest.mark.skipif(not ARQUIVOS, reason="fixtures da vertical ausentes")
@pytest.mark.parametrize("arquivo", ARQUIVOS, ids=lambda p: p.parent.name)
def test_todo_item_emitido_pela_vertical_e_aceito_e_a_repeticao_nao_muda_nada(
    conn: sqlite3.Connection, mon: int, arquivo: Path
) -> None:
    itens = _itens(arquivo)
    codigos = {i["codigo_na_fonte"] for i in itens}

    def registra(minutos: int, lista: list[dict[str, Any]]) -> ResumoVerificacao:
        momento = T0 + timedelta(minutes=minutos)
        copia = [{**i, "coletado_em": iso_z(momento)} for i in lista]
        return registrar_verificacao(
            conn,
            mon,
            [ResultadoFonte("olx-imoveis", "ok", "completed", {}, copia)],
            origem="agendada",
            agora=momento,
        )

    primeira = registra(0, itens)
    assert primeira.itens_invalidos == 0, arquivo.parent.name
    assert primeira.baseline and primeira.novos == 0
    assert conn.execute("SELECT COUNT(*) FROM anuncio").fetchone()[0] == len(codigos)
    ofertas = conn.execute("SELECT COUNT(*) FROM oferta").fetchone()[0]
    assert ofertas == len(codigos)
    # o total mensal gravado pelo banco bate com o que a vertical calculou (D19)
    por_codigo = {i["codigo_na_fonte"]: i for i in itens}
    for linha in conn.execute(
        "SELECT a.codigo_na_fonte, o.total_mensal_cent FROM oferta o JOIN anuncio a"
        " ON a.id = o.anuncio_id"
    ):
        assert (
            linha["total_mensal_cent"] == por_codigo[linha["codigo_na_fonte"]]["total_mensal_cent"]
        )

    segunda = registra(60, itens)
    assert (segunda.novos, segunda.quedas, segunda.reaparecidos, segunda.itens_invalidos) == (
        0,
        0,
        0,
        0,
    )
    assert conn.execute("SELECT COUNT(*) FROM oferta").fetchone()[0] == ofertas
    assert conn.execute("SELECT COUNT(*) FROM evento").fetchone()[0] == 0
