"""Registro de uma verificação: status, contadores, novidade, queda, estado, reaparição, saúde."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from scraper_platform.store import (
    OpcoesMonitoramento,
    ResultadoFonte,
    ResumoVerificacao,
    atualizar_monitoramento,
    encerrar_verificacoes_orfas,
    falhar_verificacao,
    historico_ofertas,
    iniciar_verificacao,
    listar_eventos,
    listar_eventos_para_notificar,
    marcar_exclusao,
    registrar_verificacao,
)

T0 = datetime(2026, 12, 7, 12, 0, 0, tzinfo=UTC)

Rodar = Callable[..., ResumoVerificacao]
FabricaItem = Callable[..., dict[str, Any]]


def em(minutos: int) -> datetime:
    return T0 + timedelta(minutes=minutos)


def _id_anuncio(conn: sqlite3.Connection, codigo: str) -> int:
    return int(
        conn.execute("SELECT id FROM anuncio WHERE codigo_na_fonte = ?", (codigo,)).fetchone()[0]
    )


def _corrente(conn: sqlite3.Connection, codigo: str) -> sqlite3.Row:
    row = conn.execute(
        "SELECT o.* FROM oferta o JOIN anuncio a ON a.id = o.anuncio_id"
        " WHERE a.codigo_na_fonte = ? AND o.substituida_em IS NULL",
        (codigo,),
    ).fetchone()
    assert row is not None
    return row


def _n(conn: sqlite3.Connection, tabela: str) -> int:
    return int(conn.execute(f"SELECT COUNT(*) FROM {tabela}").fetchone()[0])  # noqa: S608


def _verificacao(conn: sqlite3.Connection, vid: int) -> sqlite3.Row:
    return conn.execute("SELECT * FROM verificacao WHERE id = ?", (vid,)).fetchone()


# ------------------------------------------------------------------------- baseline e novidade


def test_primeira_execucao_e_baseline_e_nao_gera_novidade(
    conn: sqlite3.Connection, mon: int, rodar: Rodar, item: FabricaItem
) -> None:
    r = rodar([item("1"), item("2")], minutos=0)
    assert (r.status, r.baseline, r.novos, r.quedas, r.reaparecidos) == ("ok", True, 0, 0, 0)
    contagens = (_n(conn, "anuncio"), _n(conn, "oferta"), _n(conn, "presenca"), _n(conn, "evento"))
    assert contagens == (2, 2, 2, 0)
    v = _verificacao(conn, r.verificacao_id)
    assert (v["baseline"], v["itens_validos"], v["finalizada_em"]) == (1, 2, "2026-12-07T12:00:00Z")


def test_novidade_so_para_anuncio_nunca_visto_no_monitoramento(
    conn: sqlite3.Connection, mon: int, rodar: Rodar, item: FabricaItem
) -> None:
    rodar([item("1")], minutos=0)
    r = rodar([item("1"), item("2")], minutos=60)
    assert (r.baseline, r.novos) == (False, 1)
    eventos = listar_eventos(conn, mon)
    assert [(e["tipo"], e["codigo_na_fonte"]) for e in eventos] == [("novo", "2")]
    assert rodar([item("1"), item("2")], minutos=120).novos == 0


def test_novidade_e_por_monitoramento_e_anuncio_global_e_um_so(
    conn: sqlite3.Connection, mon: int, mon2: int, rodar: Rodar, item: FabricaItem
) -> None:
    rodar([item("1")], minutos=0)
    rodar([item("1")], minutos=1, monitoramento=mon2)
    r = rodar([item("1"), item("2")], minutos=60, monitoramento=mon2)
    assert r.novos == 1
    assert _n(conn, "anuncio") == 2
    assert listar_eventos(conn, mon) == []
    # o monitoramento 1 ainda não viu o 2: para ele é novidade
    assert rodar([item("1"), item("2")], minutos=61).novos == 1


def test_novo_renovado_grava_evento_mas_nao_notifica(
    conn: sqlite3.Connection, mon: int, rodar: Rodar, item: FabricaItem
) -> None:
    rodar([item("1")], minutos=0)
    r = rodar(
        [
            item("2"),
            item("3", atributos={"renovado_ha_s": 3600}),
            item("4", atributos={"renovado_ha_s": 0}),
        ],
        minutos=60,
    )
    assert r.novos == 3
    por_codigo = {e["codigo_na_fonte"]: e for e in listar_eventos(conn, mon)}
    assert por_codigo["3"]["dados"] == {"renovado": True, "renovado_ha_s": 3600}
    assert por_codigo["2"]["dados"] is None
    fila = {e["anuncio_id"] for e in listar_eventos_para_notificar(conn, mon)}
    assert fila == {_id_anuncio(conn, "2"), _id_anuncio(conn, "4")}


def test_fila_de_notificacao_respeita_o_liga_desliga_do_monitoramento(
    conn: sqlite3.Connection, mon: int, rodar: Rodar, item: FabricaItem
) -> None:
    rodar([item("1")], minutos=0)
    rodar([item("1"), item("2")], minutos=60)
    assert len(listar_eventos_para_notificar(conn)) == 1
    atualizar_monitoramento(conn, mon, agora=em(61), notificar=False)
    assert listar_eventos_para_notificar(conn) == []


# ------------------------------------------------------------------------- queda de preço


def test_queda_de_preco_de_aluguel_gera_evento_com_de_e_para(
    conn: sqlite3.Connection, mon: int, rodar: Rodar, item: FabricaItem
) -> None:
    rodar([item("1", preco_aluguel_cent=300000)], minutos=0)
    r = rodar([item("1", preco_aluguel_cent=290000)], minutos=60)
    assert (r.quedas, r.novos) == (1, 0)
    (e,) = listar_eventos(conn, mon)
    assert e["tipo"] == "queda_preco"
    assert e["dados"] == {"campo": "preco_aluguel", "de_cent": 300000, "para_cent": 290000}
    assert _n(conn, "oferta") == 2
    assert _corrente(conn, "1")["total_mensal_cent"] == 290000 + 50000 + 10000


def test_queda_de_preco_de_venda(
    conn: sqlite3.Connection, mon: int, rodar: Rodar, item: FabricaItem
) -> None:
    venda: dict[str, Any] = {
        "finalidade": "venda",
        "preco_aluguel_cent": None,
        "total_mensal_cent": None,
    }
    rodar([item("1", preco_venda_cent=50000000, **venda)], minutos=0)
    r = rodar([item("1", preco_venda_cent=49000000, **venda)], minutos=60)
    assert r.quedas == 1
    assert listar_eventos(conn, mon)[0]["dados"]["campo"] == "preco_venda"


def test_variacao_pequena_e_alta_nao_geram_queda_mas_geram_historico(
    conn: sqlite3.Connection, mon: int, rodar: Rodar, item: FabricaItem
) -> None:
    rodar([item("1", preco_aluguel_cent=300000)], minutos=0)
    assert rodar([item("1", preco_aluguel_cent=299950)], minutos=60).quedas == 0  # R$ 0,50
    assert rodar([item("1", preco_aluguel_cent=350000)], minutos=120).quedas == 0  # alta
    assert rodar([item("1", preco_aluguel_cent=349900)], minutos=180).quedas == 1  # R$ 1,00
    historico = historico_ofertas(conn, _id_anuncio(conn, "1"))
    assert [h["mudanca"] for h in historico] == ["inicial", "preco", "preco", "preco"]
    assert [h["preco_aluguel_cent"] for h in historico] == [300000, 299950, 350000, 349900]


def test_tolerancia_vem_das_opcoes_do_monitoramento(
    conn: sqlite3.Connection, mon: int, rodar: Rodar, item: FabricaItem
) -> None:
    atualizar_monitoramento(conn, mon, agora=em(0), opcoes=OpcoesMonitoramento(queda_min_cent=5000))
    rodar([item("1", preco_aluguel_cent=300000)], minutos=0)
    assert rodar([item("1", preco_aluguel_cent=297000)], minutos=60).quedas == 0
    assert rodar([item("1", preco_aluguel_cent=291000)], minutos=120).quedas == 1


def test_condominio_e_iptu_nao_geram_queda_mas_geram_estado_novo(
    conn: sqlite3.Connection, mon: int, rodar: Rodar, item: FabricaItem
) -> None:
    rodar([item("1", atributos={"condominio_cent": 50000, "iptu_cent": 10000})], minutos=0)
    r = rodar([item("1", atributos={"condominio_cent": 20000, "iptu_cent": 1000})], minutos=60)
    assert r.quedas == 0
    historico = historico_ofertas(conn, _id_anuncio(conn, "1"))
    assert [h["mudanca"] for h in historico] == ["inicial", "custos"]


def test_preco_que_some_ou_volta_nao_e_queda(
    conn: sqlite3.Connection, mon: int, rodar: Rodar, item: FabricaItem
) -> None:
    rodar([item("1", preco_aluguel_cent=300000)], minutos=0)
    sem_preco: dict[str, Any] = {"preco_aluguel_cent": None, "total_mensal_cent": None}
    assert rodar([item("1", **sem_preco)], minutos=60).quedas == 0
    assert rodar([item("1", preco_aluguel_cent=100000)], minutos=120).quedas == 0


def test_cada_monitoramento_compara_com_o_que_ele_mesmo_viu(
    conn: sqlite3.Connection, mon: int, mon2: int, rodar: Rodar, item: FabricaItem
) -> None:
    rodar([item("1", preco_aluguel_cent=300000)], minutos=0)
    rodar([item("1", preco_aluguel_cent=300000)], minutos=1, monitoramento=mon2)
    r2 = rodar([item("1", preco_aluguel_cent=280000)], minutos=60, monitoramento=mon2)
    assert r2.quedas == 1
    # o monitoramento 1 nunca viu 300000 -> 280000 ainda: recebe a sua queda
    r1 = rodar([item("1", preco_aluguel_cent=280000)], minutos=61)
    assert r1.quedas == 1


# ------------------------------------------------------------------------- estado da oferta


def test_condominio_zero_e_diferente_de_nulo(
    conn: sqlite3.Connection, mon: int, rodar: Rodar, item: FabricaItem
) -> None:
    rodar([item("1", atributos={"condominio_cent": 0})], minutos=0)
    assert _corrente(conn, "1")["condominio_cent"] == 0
    rodar([item("1", atributos={"condominio_cent": None})], minutos=60)
    atual = _corrente(conn, "1")
    assert atual["condominio_cent"] is None
    assert _n(conn, "oferta") == 2  # 0 -> NULL é mudança de estado
    assert json.loads(atual["chave_estado"])[3] is None
    assert atual["total_completo"] == 0  # falta condomínio: o total é só limite inferior


def test_estado_igual_atualiza_no_lugar(
    conn: sqlite3.Connection, mon: int, rodar: Rodar, item: FabricaItem
) -> None:
    rodar([item("1")], minutos=0)
    antes = _corrente(conn, "1")
    rodar([item("1", destaque_fonte=True, fixado_topo=True, profissional=False)], minutos=60)
    depois = _corrente(conn, "1")
    assert _n(conn, "oferta") == 1
    assert depois["id"] == antes["id"]
    assert depois["vigente_desde"] == "2026-12-07T12:00:00Z"
    assert depois["visto_ate"] == "2026-12-07T13:00:00Z"
    assert (depois["destaque_fonte"], depois["fixado_topo"], depois["profissional"]) == (1, 1, 0)


def test_renovacao_atualiza_no_lugar_e_nao_cria_oferta(
    conn: sqlite3.Connection, mon: int, rodar: Rodar, item: FabricaItem
) -> None:
    rodar([item("1")], minutos=0)
    r = rodar(
        [
            item(
                "1",
                anunciado_em="2026-12-07T12:30:00Z",
                localizacao_texto="Santos, Boqueirão (Orla)",
                preco_anterior_fonte_cent=310000,
                atributos={"renovado_ha_s": 600},
            )
        ],
        minutos=60,
    )
    assert (r.novos, r.quedas) == (0, 0)
    assert _n(conn, "oferta") == 1
    o = _corrente(conn, "1")
    assert o["anunciado_em"] == "2026-12-07T12:30:00Z"
    assert o["localizacao_texto"] == "Santos, Boqueirão (Orla)"
    assert o["preco_anterior_fonte_cent"] == 310000
    assert json.loads(o["atributos_json"])["renovado_ha_s"] == 600


def test_chave_de_estado_tem_os_13_campos_da_d99_em_ordem_fixa(
    conn: sqlite3.Connection, mon: int, rodar: Rodar, item: FabricaItem
) -> None:
    rodar([item("1")], minutos=0)
    assert json.loads(_corrente(conn, "1")["chave_estado"]) == [
        "aluguel",
        None,
        300000,
        50000,
        10000,
        1,
        80.0,
        2,
        1,
        1,
        "SP",
        "Santos",
        "Boqueirão",
    ]


def test_mudar_um_campo_da_chave_fecha_a_oferta_e_abre_outra(
    conn: sqlite3.Connection, mon: int, rodar: Rodar, item: FabricaItem
) -> None:
    rodar([item("1")], minutos=0)
    rodar([item("1", bairro="Gonzaga")], minutos=60)
    ofertas = conn.execute("SELECT * FROM oferta ORDER BY id").fetchall()
    assert len(ofertas) == 2
    assert ofertas[0]["substituida_em"] == "2026-12-07T13:00:00Z"
    assert ofertas[0]["visto_ate"] == "2026-12-07T12:00:00Z"
    assert (ofertas[1]["vigente_desde"], ofertas[1]["substituida_em"]) == (
        "2026-12-07T13:00:00Z",
        None,
    )


def test_mapeamento_do_item_para_as_colunas(
    conn: sqlite3.Connection, mon: int, rodar: Rodar, item: FabricaItem
) -> None:
    rodar(
        [
            item(
                "1",
                total_mensal_cent=999,  # ignorado: a coluna é gerada pelo banco
                atributos={"garagem_coberta": None, "extra": "x"},
            )
        ],
        minutos=0,
    )
    o = _corrente(conn, "1")
    assert o["total_mensal_cent"] == 300000 + 50000 + 10000
    assert o["total_completo"] == 1
    assert (o["tipo_imovel_id"], o["area_m2"], o["quartos"], o["vagas"]) == (1, 80.0, 2, 1)
    assert (o["profissional"], o["destaque_fonte"]) == (1, 0)
    assert o["verificacao_id"] is not None
    assert json.loads(o["atributos_json"]) == {
        "categoria_id": "1002",
        "extra": "x",
        "renovado_ha_s": 0,
        "tipo_imovel_bruto": "Aluguel - apartamento padrão",
    }
    a = conn.execute("SELECT * FROM anuncio").fetchone()
    assert a["codigo_na_fonte"] == "1"
    assert a["primeira_vez"] == a["ultimo_visto"] == "2026-12-07T12:00:00Z"


def test_item_de_venda_nao_tem_total_mensal_e_tipo_nulo_fica_nulo(
    conn: sqlite3.Connection, mon: int, rodar: Rodar, item: FabricaItem
) -> None:
    rodar(
        [
            item(
                "1",
                finalidade="venda",
                preco_venda_cent=40000000,
                preco_aluguel_cent=None,
                atributos={"tipo_imovel": None},
            )
        ],
        minutos=0,
    )
    o = _corrente(conn, "1")
    assert (o["total_mensal_cent"], o["total_completo"], o["tipo_imovel_id"]) == (None, None, None)


def test_link_e_titulo_mudam_no_lugar_e_imagem_nao_e_apagada(
    conn: sqlite3.Connection, mon: int, rodar: Rodar, item: FabricaItem
) -> None:
    rodar([item("1")], minutos=0)
    novo = item("1", link="https://x.invalid/novo-slug", titulo="Outro título", imagem=None)
    rodar([novo], minutos=60)
    a = conn.execute("SELECT * FROM anuncio").fetchone()
    assert (a["link"], a["titulo"]) == ("https://x.invalid/novo-slug", "Outro título")
    assert a["imagem"] == "https://img.fixture.invalid/1.jpg"
    assert (a["primeira_vez"], a["ultimo_visto"]) == (
        "2026-12-07T12:00:00Z",
        "2026-12-07T13:00:00Z",
    )
    assert _n(conn, "anuncio") == 1


def test_duplicata_do_mesmo_anuncio_na_verificacao_a_primeira_vence(
    conn: sqlite3.Connection, mon: int, rodar: Rodar, item: FabricaItem
) -> None:
    itens = [item("1", preco_aluguel_cent=300000), item("1", preco_aluguel_cent=1), item("2")]
    r = rodar(itens, minutos=0)
    assert r.itens_duplicados == 1
    assert _corrente(conn, "1")["preco_aluguel_cent"] == 300000
    assert _n(conn, "anuncio") == 2
    stats = json.loads(_verificacao(conn, r.verificacao_id)["estatisticas_json"])
    assert stats["itens_duplicados"] == 1


# ------------------------------------------------------------------------- reaparição


def _prepara_excluido(
    conn: sqlite3.Connection, rodar: Rodar, item: FabricaItem, mon: int, motivo: str
) -> int:
    rodar([item("A"), item("B")], minutos=0)
    anuncio = _id_anuncio(conn, "A")
    marcar_exclusao(conn, mon, anuncio, True, agora=em(1), motivo=motivo)
    return anuncio


def _marca(conn: sqlite3.Connection, mon: int, anuncio: int) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT * FROM marca_anuncio WHERE monitoramento_id = ? AND anuncio_id = ?", (mon, anuncio)
    ).fetchone()


def test_reaparicao_desfaz_exclusao_encerrada_depois_de_ausencia(
    conn: sqlite3.Connection, mon: int, rodar: Rodar, item: FabricaItem
) -> None:
    anuncio = _prepara_excluido(conn, rodar, item, mon, "encerrado")
    rodar([item("B")], minutos=60)  # A ausente numa verificação ok completa
    r = rodar([item("A"), item("B")], minutos=120)
    assert r.reaparecidos == 1
    assert _marca(conn, mon, anuncio) is None  # sem favorito, a linha some
    assert [e["tipo"] for e in listar_eventos(conn, mon)] == ["reaparecido"]


def test_reaparicao_nao_desfaz_exclusao_descartada(
    conn: sqlite3.Connection, mon: int, rodar: Rodar, item: FabricaItem
) -> None:
    anuncio = _prepara_excluido(conn, rodar, item, mon, "descartado")
    rodar([item("B")], minutos=60)
    r = rodar([item("A"), item("B")], minutos=120)
    assert r.reaparecidos == 0
    marca = _marca(conn, mon, anuncio)
    assert marca is not None and marca["excluido"] == 1
    assert listar_eventos(conn, mon) == []


def test_exclusao_encerrada_de_anuncio_que_nunca_saiu_da_lista_continua(
    conn: sqlite3.Connection, mon: int, rodar: Rodar, item: FabricaItem
) -> None:
    anuncio = _prepara_excluido(conn, rodar, item, mon, "encerrado")
    r = rodar([item("A"), item("B")], minutos=60)
    assert r.reaparecidos == 0
    marca = _marca(conn, mon, anuncio)
    assert marca is not None and marca["excluido"] == 1


def test_ausencia_em_busca_incompleta_nao_vale_como_ausencia(
    conn: sqlite3.Connection, mon: int, rodar: Rodar, item: FabricaItem
) -> None:
    anuncio = _prepara_excluido(conn, rodar, item, mon, "encerrado")
    rodar([item("B")], minutos=60, stop_reason="max_pages")  # fora da janela, não ausente
    assert rodar([item("A"), item("B")], minutos=120).reaparecidos == 0
    marca = _marca(conn, mon, anuncio)
    assert marca is not None and marca["excluido"] == 1


def test_reaparecido_vence_queda_e_excluido_nao_gera_queda(
    conn: sqlite3.Connection, mon: int, rodar: Rodar, item: FabricaItem
) -> None:
    rodar([item("A", preco_aluguel_cent=300000), item("B", preco_aluguel_cent=300000)], minutos=0)
    marcar_exclusao(conn, mon, _id_anuncio(conn, "A"), True, agora=em(1), motivo="encerrado")
    marcar_exclusao(conn, mon, _id_anuncio(conn, "B"), True, agora=em(1), motivo="descartado")
    rodar([], minutos=60, outcome="ok_empty_verified")
    novos = [item("A", preco_aluguel_cent=200000), item("B", preco_aluguel_cent=200000)]
    r = rodar(novos, minutos=120)
    assert (r.reaparecidos, r.quedas) == (1, 0)
    assert [e["tipo"] for e in listar_eventos(conn, mon)] == ["reaparecido"]


# ------------------------------------------------------------------------- status e contadores


@pytest.mark.parametrize(
    ("outcome", "stop_reason", "status"),
    [
        ("ok", "completed", "ok"),
        ("ok", "max_pages", "ok"),
        ("ok_empty_verified", "completed", "ok"),
        ("ok_empty_filtered", "completed", "ok"),
        ("partial", "error", "parcial"),
        ("failed", "error", "falha"),
        ("skipped_breaker", "breaker", "pulada"),
        ("skipped_budget", "budget", "pulada"),
    ],
)
def test_status_da_verificacao_por_desfecho_d97(
    conn: sqlite3.Connection,
    mon: int,
    rodar: Rodar,
    item: FabricaItem,
    outcome: str,
    stop_reason: str,
    status: str,
) -> None:
    itens = [item("1")] if outcome in ("ok", "partial") else []
    r = rodar(itens, minutos=0, outcome=outcome, stop_reason=stop_reason)
    assert r.status == status
    v = _verificacao(conn, r.verificacao_id)
    assert v["status"] == status
    stats = json.loads(v["estatisticas_json"])
    assert stats["fontes"]["olx-imoveis"]["stop_reason"] == stop_reason
    assert stats["status_por_fonte"] == {"olx-imoveis": status}
    assert (v["erro"] is None) == (status == "ok")


def test_outcome_desconhecido_e_recusado_sem_gravar_nada(
    conn: sqlite3.Connection, mon: int, rodar: Rodar
) -> None:
    with pytest.raises(ValueError, match="outcome"):
        rodar([], minutos=0, outcome="quebrou")
    assert _n(conn, "verificacao") == 0


def _res(slug: str, outcome: str, **kw: Any) -> ResultadoFonte:
    return ResultadoFonte(
        slug,
        outcome,
        kw.pop("stop_reason", "completed"),
        kw.pop("estatisticas", {}),
        kw.pop("itens", []),
    )


@pytest.mark.parametrize(
    ("desfechos", "esperado"),
    [
        (("ok", "ok_empty_verified"), "ok"),
        (("ok", "partial"), "parcial"),
        (("ok", "failed"), "falha"),
        (("partial", "failed"), "falha"),
        (("ok", "skipped_breaker"), "parcial"),
        (("skipped_breaker", "skipped_budget"), "pulada"),
        (("partial", "skipped_breaker"), "parcial"),
        (("failed", "skipped_breaker"), "falha"),
    ],
)
def test_status_com_varias_fontes_e_o_pior_entre_elas(
    conn: sqlite3.Connection, mon: int, rodar: Rodar, desfechos: tuple[str, str], esperado: str
) -> None:
    resultados = [_res("olx-imoveis", desfechos[0]), _res("outra-fonte", desfechos[1])]
    r = rodar(minutos=0, resultados=resultados)
    assert r.status == esperado
    stats = json.loads(_verificacao(conn, r.verificacao_id)["estatisticas_json"])
    assert set(stats["fontes"]) == {"olx-imoveis", "outra-fonte"}


def test_ok_com_falha_vira_falha_e_grava_os_itens_da_fonte_boa(
    conn: sqlite3.Connection, mon: int, rodar: Rodar, item: FabricaItem
) -> None:
    """D104 itens 1 e 2: status ``falha``, itens da fonte ``ok`` gravados, chaves da plataforma."""
    boa = ResultadoFonte("olx-imoveis", "ok", "completed", {}, [item("1"), item("2")])
    ruim = ResultadoFonte("outra-fonte", "failed", "error", {}, [])
    r = rodar(minutos=0, resultados=[boa, ruim])
    assert (r.status, r.itens_validos) == ("falha", 2)
    gravados = conn.execute(
        "SELECT a.codigo_na_fonte FROM presenca p JOIN anuncio a ON a.id = p.anuncio_id"
        " WHERE p.monitoramento_id = ? ORDER BY 1",
        (mon,),
    ).fetchall()
    assert [g[0] for g in gravados] == ["1", "2"]
    stats = json.loads(_verificacao(conn, r.verificacao_id)["estatisticas_json"])
    assert stats["itens_por_fonte"] == {"olx-imoveis": 2, "outra-fonte": 0}
    assert stats["cobertura_completa"] == {"olx-imoveis": False, "outra-fonte": False}
    assert set(stats["hashes"]) == {"olx-imoveis", "outra-fonte"}
    assert all(h.count(":") == 1 for h in stats["hashes"].values())


def test_contadores_somam_as_fontes_e_separam_filtro_de_defeito_de_dado(
    conn: sqlite3.Connection, mon: int, rodar: Rodar, item: FabricaItem
) -> None:
    a = ResultadoFonte(
        "olx-imoveis",
        "ok",
        "completed",
        {
            "n_paginas": 3,
            "itens_brutos": 150,
            "descartados_por_motivo": {
                "pos:cidade_diferente": 10,
                "pos:preco_acima_do_maximo": 2,
                "pos:finalidade_conflitante": 7,
                "pos:tipo_conflitante": 1,
                "sem_listid": 4,  # não é `pos:`: não conta como filtro
            },
        },
        [item("1"), item("2")],
    )
    b = ResultadoFonte(
        "outra-fonte",
        "ok",
        "max_pages",
        {"paginas": [{}, {}], "itens_brutos": 40, "descartados_por_motivo": {"pos:sem_bairro": 3}},
        [item("9", fonte="outra-fonte")],
    )
    r = rodar(minutos=0, resultados=[a, b])
    assert (r.paginas, r.itens_brutos, r.itens_validos, r.itens_filtrados) == (5, 190, 3, 15)
    v = _verificacao(conn, r.verificacao_id)
    assert (v["paginas"], v["itens_brutos"], v["itens_validos"], v["itens_filtrados"]) == (
        5,
        190,
        3,
        15,
    )
    stats = json.loads(v["estatisticas_json"])
    assert (stats["finalidade_conflitante"], stats["tipo_conflitante"]) == (7, 1)
    assert stats["fontes"]["olx-imoveis"]["n_paginas"] == 3
    assert stats["fontes"]["outra-fonte"]["stop_reason"] == "max_pages"
    assert _n(conn, "anuncio") == 3


def test_codigo_igual_em_fontes_diferentes_sao_anuncios_diferentes(
    conn: sqlite3.Connection, mon: int, rodar: Rodar, item: FabricaItem
) -> None:
    rodar(
        minutos=0,
        resultados=[
            _res("olx-imoveis", "ok", itens=[item("1")]),
            _res("outra-fonte", "ok", itens=[item("1", fonte="outra-fonte")]),
        ],
    )
    assert _n(conn, "anuncio") == 2


# ------------------------------------------------------------------------- itens inválidos


@pytest.mark.parametrize(
    ("campos", "motivo"),
    [
        ({"codigo_na_fonte": ""}, "codigo_na_fonte_ausente"),
        ({"link": None}, "link_ausente"),
        ({"titulo": "  "}, "titulo_ausente"),
        ({"finalidade": "ambas"}, "finalidade_invalida"),
        ({"preco_venda_cent": 100}, "preco_venda_sem_finalidade_venda"),
        ({"finalidade": None}, "preco_aluguel_sem_finalidade_aluguel"),
        ({"preco_aluguel_cent": -1}, "preco_aluguel_invalido"),
        ({"preco_aluguel_cent": 10.5}, "preco_aluguel_invalido"),
        ({"uf": "sp"}, "uf_invalida"),
        ({"anunciado_em": "ontem"}, "anunciado_em_invalido"),
        ({"coletado_em": "2026-02-31T00:00:00Z"}, "coletado_em_invalido"),
        ({"destaque_fonte": "sim"}, "destaque_fonte_invalido"),
        ({"fonte": "outra-fonte"}, "fonte_divergente"),
        ({"atributos": {"tipo_imovel": "castelo"}}, "tipo_imovel_desconhecido"),
        ({"atributos": {"quartos": -2}}, "quartos_invalido"),
        ({"atributos": {"quartos": True}}, "quartos_invalido"),
        ({"atributos": {"area_m2": -1.0}}, "area_invalida"),
        ({"atributos": {"condominio_cent": "10"}}, "condominio_invalido"),
        ({"atributos": {"extra": object()}}, "atributos_nao_serializaveis"),
    ],
)
def test_item_invalido_e_descartado_e_contado_sem_derrubar_a_verificacao(
    conn: sqlite3.Connection,
    mon: int,
    rodar: Rodar,
    item: FabricaItem,
    campos: dict[str, Any],
    motivo: str,
) -> None:
    ruim = item("2", **campos)
    r = rodar([item("1"), ruim], minutos=0)
    assert r.status == "ok"
    assert (r.itens_validos, r.itens_invalidos) == (2, 1)  # D102: itens_validos = len(itens)
    assert _n(conn, "anuncio") == 1
    stats = json.loads(_verificacao(conn, r.verificacao_id)["estatisticas_json"])
    assert stats["itens_invalidos"] == 1
    assert stats["itens_invalidos_por_motivo"] == {motivo: 1}


def test_item_invalido_nao_atualiza_o_estado_do_anuncio_conhecido(
    conn: sqlite3.Connection, mon: int, rodar: Rodar, item: FabricaItem
) -> None:
    rodar([item("1")], minutos=0)
    r = rodar([item("1", preco_aluguel_cent=-5)], minutos=60)
    assert r.itens_invalidos == 1
    assert _corrente(conn, "1")["preco_aluguel_cent"] == 300000
    assert _corrente(conn, "1")["visto_ate"] == "2026-12-07T12:00:00Z"


def test_item_sem_coletado_em_usa_o_instante_da_verificacao(
    conn: sqlite3.Connection, mon: int, item: FabricaItem
) -> None:
    bruto = item("1")
    assert "coletado_em" not in bruto
    registrar_verificacao(
        conn,
        mon,
        [ResultadoFonte("olx-imoveis", "ok", "completed", {}, [bruto])],
        origem="manual",
        agora=em(30),
    )
    assert conn.execute("SELECT primeira_vez FROM anuncio").fetchone()[0] == "2026-12-07T12:30:00Z"


def test_coletado_em_do_item_alimenta_as_datas(
    conn: sqlite3.Connection, mon: int, rodar: Rodar, item: FabricaItem
) -> None:
    rodar([item("1", coletado_em="2026-12-07T11:55:00Z")], minutos=0)
    a = conn.execute("SELECT * FROM anuncio").fetchone()
    o = _corrente(conn, "1")
    p = conn.execute("SELECT * FROM presenca").fetchone()
    assert (a["primeira_vez"], a["ultimo_visto"]) == ("2026-12-07T11:55:00Z",) * 2
    assert (o["vigente_desde"], o["visto_ate"]) == ("2026-12-07T11:55:00Z",) * 2
    assert (p["primeira_vez"], p["ultima_vez"]) == ("2026-12-07T11:55:00Z",) * 2
    # ISO com deslocamento é normalizado para UTC com Z
    rodar([item("1", coletado_em="2026-12-07T09:30:00-03:00")], minutos=60)
    assert _corrente(conn, "1")["visto_ate"] == "2026-12-07T12:30:00Z"


# ------------------------------------------------------------------------- ciclo de vida


def test_baseline_dura_ate_a_primeira_ok_e_pulada_nao_conta(
    conn: sqlite3.Connection, mon: int, rodar: Rodar, item: FabricaItem
) -> None:
    pulada = rodar([], minutos=0, outcome="skipped_breaker", stop_reason="breaker")
    assert (pulada.status, pulada.baseline) == ("pulada", False)
    falha = rodar([], minutos=10, outcome="failed", stop_reason="error")
    parcial = rodar([item("1")], minutos=20, outcome="partial", stop_reason="error")
    assert (falha.baseline, parcial.baseline) == (True, True)
    assert parcial.novos == 0
    primeira_ok = rodar([item("1"), item("2")], minutos=30)
    assert (primeira_ok.status, primeira_ok.baseline, primeira_ok.novos) == ("ok", True, 0)
    segunda = rodar([item("1"), item("2"), item("3")], minutos=40)
    assert (segunda.baseline, segunda.novos) == (False, 1)


def test_verificacao_nasce_no_inicio_e_e_fechada_no_registro(
    conn: sqlite3.Connection, mon: int, item: FabricaItem
) -> None:
    vid = iniciar_verificacao(conn, mon, origem="manual", agora=em(0))
    v = _verificacao(conn, vid)
    assert (v["finalizada_em"], v["status"], v["origem"], v["iniciada_em"]) == (
        None,
        "falha",
        "manual",
        "2026-12-07T12:00:00Z",
    )
    r = registrar_verificacao(
        conn,
        mon,
        [ResultadoFonte("olx-imoveis", "ok", "completed", {}, [item("1")])],
        origem="manual",
        agora=em(0),
        verificacao_id=vid,
        finalizada_em=em(2),
    )
    assert r.verificacao_id == vid
    v = _verificacao(conn, vid)
    assert (v["status"], v["finalizada_em"], v["iniciada_em"]) == (
        "ok",
        "2026-12-07T12:02:00Z",
        "2026-12-07T12:00:00Z",
    )
    assert _n(conn, "verificacao") == 1
    with pytest.raises(ValueError, match="finalizada"):
        registrar_verificacao(
            conn,
            mon,
            [ResultadoFonte("olx-imoveis", "ok")],
            origem="manual",
            agora=em(3),
            verificacao_id=vid,
        )
    assert _verificacao(conn, vid)["status"] == "ok"  # a recusa não estraga a verificação


def test_verificacao_de_outro_monitoramento_ou_inexistente_e_recusada(
    conn: sqlite3.Connection, mon: int, mon2: int
) -> None:
    vid = iniciar_verificacao(conn, mon2, origem="agendada", agora=em(0))
    for monitoramento, verificacao in ((mon, vid), (mon, 999), (999, None)):
        with pytest.raises(LookupError):
            registrar_verificacao(
                conn,
                monitoramento,
                [ResultadoFonte("olx-imoveis", "ok")],
                origem="agendada",
                agora=em(1),
                verificacao_id=verificacao,
            )
    assert (
        _verificacao(conn, vid)["finalizada_em"] is None
    )  # a de outro monitoramento ficou intacta


def test_execucao_interrompida_vira_falha_e_nao_conta_como_ok(
    conn: sqlite3.Connection, mon: int, rodar: Rodar, item: FabricaItem
) -> None:
    orfa = iniciar_verificacao(conn, mon, origem="agendada", agora=em(0))
    assert encerrar_verificacoes_orfas(conn, agora=em(5)) == 1
    v = _verificacao(conn, orfa)
    assert (v["status"], v["finalizada_em"]) == ("falha", "2026-12-07T12:05:00Z")
    assert "interrompida" in v["erro"]
    r = rodar([item("1")], minutos=10)
    assert (r.status, r.baseline) == ("ok", True)  # a órfã não era `ok`: ainda é a primeira
    falhada = iniciar_verificacao(conn, mon, origem="agendada", agora=em(20))
    falhar_verificacao(conn, falhada, "ConnectionError: sem rede", agora=em(21))
    assert _verificacao(conn, falhada)["erro"] == "ConnectionError: sem rede"
    assert encerrar_verificacoes_orfas(conn, agora=em(30)) == 0


def test_erro_na_gravacao_desfaz_tudo_e_a_verificacao_fica_falha(
    conn: sqlite3.Connection,
    mon: int,
    rodar: Rodar,
    item: FabricaItem,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from scraper_platform.store import verificacoes

    original = verificacoes._aplica_item
    chamadas: list[int] = []

    def quebra(*args: Any, **kwargs: Any) -> Any:
        chamadas.append(1)
        if len(chamadas) == 2:
            raise RuntimeError("disco cheio")
        return original(*args, **kwargs)

    monkeypatch.setattr(verificacoes, "_aplica_item", quebra)
    with pytest.raises(RuntimeError, match="disco cheio"):
        rodar([item("1"), item("2")], minutos=0)
    assert (_n(conn, "anuncio"), _n(conn, "oferta"), _n(conn, "presenca")) == (0, 0, 0)
    (v,) = conn.execute("SELECT * FROM verificacao").fetchall()
    assert v["status"] == "falha" and v["finalizada_em"] is not None
    assert "disco cheio" in v["erro"]
    assert not conn.in_transaction


def test_argumentos_invalidos_sao_recusados_antes_de_criar_a_verificacao(
    conn: sqlite3.Connection, mon: int, rodar: Rodar
) -> None:
    with pytest.raises(LookupError, match="catálogo"):
        rodar([], minutos=0, fonte="desconhecida")
    assert _n(conn, "verificacao") == 0
    with pytest.raises(ValueError, match="vazio"):
        registrar_verificacao(conn, mon, [], origem="manual", agora=em(0))
    with pytest.raises(ValueError, match="repetida"):
        rodar(minutos=0, resultados=[_res("olx-imoveis", "ok"), _res("olx-imoveis", "ok")])
    with pytest.raises(ValueError, match="origem"):
        iniciar_verificacao(conn, mon, origem="telepatia", agora=em(0))
    assert _n(conn, "verificacao") == 0


def test_monitoramento_guarda_ultima_execucao_e_ultima_falha(
    conn: sqlite3.Connection, mon: int, rodar: Rodar, item: FabricaItem
) -> None:
    rodar([], minutos=0, outcome="skipped_budget", stop_reason="budget")
    m = conn.execute("SELECT * FROM monitoramento").fetchone()
    assert (m["ultima_execucao_em"], m["ultima_falha_em"]) == (None, None)  # pulada não conta
    rodar([item("1")], minutos=10)
    erros = {"erros": ["HTTP 403"]}
    rodar([], minutos=20, outcome="failed", stop_reason="error", estatisticas=erros)
    m = conn.execute("SELECT * FROM monitoramento").fetchone()
    assert m["ultima_execucao_em"] == "2026-12-07T12:20:00Z"
    assert m["ultima_falha_em"] == "2026-12-07T12:20:00Z"
    assert "HTTP 403" in m["ultima_falha_msg"]


# ------------------------------------------------------------------------- saúde e log


def test_grava_resumo_de_fonte_saude_e_requisicao_log(
    conn: sqlite3.Connection, mon: int, rodar: Rodar, item: FabricaItem
) -> None:
    req = {
        "url": "https://www.olx.com.br/x",
        "status_http": 403,
        "tipo": "blocked",
        "duracao_ms": 120,
        "bytes": 10,
        "tentativa": 1,
        "espera_s": 7.5,
        "multiplicador": 2.0,
    }
    disjuntor = {
        "estado": "aberto",
        "falhas": {"blocked": 2},
        "aberturas": 1,
        "aberto_ate": "2026-12-07T12:30:00Z",
    }
    rodar(
        [],
        minutos=0,
        outcome="failed",
        stop_reason="error",
        estatisticas={"disjuntor": disjuntor},
        requisicoes=[
            {**req, "em": "2026-12-07T11:59:00Z"},
            {**req, "tipo": "inexistente"},  # descartada
            {**req, "tentativa": 0},  # descartada
            {**req, "status_http": None, "tipo": "network"},
        ],
    )
    s = conn.execute("SELECT * FROM fonte_saude").fetchone()
    assert (s["estado"], s["aberturas"], s["aberto_ate"]) == ("aberto", 1, "2026-12-07T12:30:00Z")
    assert json.loads(s["falhas_json"]) == {"blocked": 2}
    assert (s["ultimo_tipo"], s["ultimo_ok_em"], s["ultima_falha_em"]) == (
        "network",
        None,
        "2026-12-07T12:00:00Z",
    )
    logs = conn.execute("SELECT * FROM requisicao_log ORDER BY id").fetchall()
    assert [(r["em"], r["tipo"], r["status_http"]) for r in logs] == [
        ("2026-12-07T11:59:00Z", "blocked", 403),
        ("2026-12-07T12:00:00Z", "network", None),
    ]
    fechado = {"estado": "fechado", "falhas": {}, "aberturas": 1}
    rodar([item("1")], minutos=60, estatisticas={"disjuntor": fechado})
    s = conn.execute("SELECT * FROM fonte_saude").fetchone()
    assert (s["estado"], s["aberto_ate"], s["ultimo_ok_em"]) == (
        "fechado",
        None,
        "2026-12-07T13:00:00Z",
    )
    assert s["ultima_falha_em"] == "2026-12-07T12:00:00Z"


def test_disjuntor_inconsistente_nao_derruba_a_verificacao(
    conn: sqlite3.Connection, mon: int, rodar: Rodar
) -> None:
    ruim: dict[str, Any] = {"estado": "aberto", "aberto_ate": None, "falhas": {}}
    r = rodar([], minutos=0, estatisticas={"disjuntor": ruim})
    assert r.status == "ok"
    assert conn.execute("SELECT estado FROM fonte_saude").fetchone()[0] == "fechado"


def test_pulada_atualiza_a_saude_da_fonte(conn: sqlite3.Connection, mon: int, rodar: Rodar) -> None:
    disjuntor = {
        "estado": "aberto",
        "falhas": {},
        "aberturas": 2,
        "aberto_ate": "2026-12-07T12:30:00Z",
    }
    rodar(
        [],
        minutos=0,
        outcome="skipped_breaker",
        stop_reason="breaker",
        estatisticas={"disjuntor": disjuntor},
    )
    linha = conn.execute("SELECT estado, aberturas FROM fonte_saude").fetchone()
    assert (linha["estado"], linha["aberturas"]) == ("aberto", 2)
