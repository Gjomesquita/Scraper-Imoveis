"""``SqliteHealthStore`` (D106, D109) e a execução com ele (D107, D108 item 4).

Sem rede (``FakeFetcher``) e sem relógio real: o ``Guard`` e o store recebem um relógio falso
que avança em ``dormir`` (D108 item 10).
"""

from __future__ import annotations

import asyncio
import json
import sqlite3
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from random import Random

import pytest
from scraper_engine import (
    EstadoDisjuntor,
    EstadoPacer,
    FakeFetcher,
    Requisicao,
    RobotsEmCache,
    VerticalRegistrada,
)
from scraper_platform.db import abrir
from scraper_platform.executor import executar_monitoramento, executar_monitoramento_async
from scraper_platform.store import (
    ESTADO_SAUDE_SQLITE,
    SqliteHealthStore,
    iniciar_verificacao,
    normaliza_host,
    obter_monitoramento,
    registrar_verificacao,
)
from scraper_platform.store.verificacoes import ResultadoFonte
from scraper_platform.tempo import iso_z

T0 = datetime(2026, 12, 7, 12, 0, 0, tzinfo=UTC)
URL_A = "https://a.example/livros/ficcao"
NovoLivros = Callable[..., int]


class RelogioFalso:
    def __init__(self, inicio: datetime = T0) -> None:
        self.t = inicio.timestamp()
        self.dormidas: list[float] = []

    def agora(self) -> float:
        return self.t

    async def dormir(self, segundos: float) -> None:
        self.dormidas.append(segundos)
        self.t += max(0.0, segundos)


def pagina(*ids: int) -> str:
    livros = ",".join(f'{{\\"bookId\\":{i},\\"title\\":\\"Livro {i}\\"}}' for i in ids)
    return (
        '<html><body><script>self.__next_f.push([1,"{\\"page\\":{\\"totalBooks\\":'
        f'{len(ids)},\\"books\\":[{livros}]}}}}"])</script></body></html>'
    )


def _requisicao(em: float, tipo: str = "ok", status: int | None = 200) -> Requisicao:
    return Requisicao(
        url=URL_A,
        em=em,
        status_http=status,
        tipo=tipo,
        duracao_ms=120,
        bytes=10,
        tentativa=1,
        espera_s=7.25,
        multiplicador=1.5,
    )


# ---------------------------------------------------------------- store isolado


def test_estado_sobrevive_a_fechar_e_reabrir_o_banco(
    conn: sqlite3.Connection, caminho_banco: Path, catalogo: dict[str, int]
) -> None:
    store = SqliteHealthStore(conn, agora=lambda: T0.timestamp())
    store.salva_pacer(
        "www.olx.com.br",
        EstadoPacer(
            multiplicador=2.0, proxima_em=T0.timestamp() + 30.2, sucessos_seguidos=1, piso_s=9.0
        ),
    )
    store.salva_disjuntor(
        "olx-imoveis",
        EstadoDisjuntor(
            estado="aberto",
            falhas={"blocked": 1},
            aberturas=2,
            aberto_ate=T0.timestamp() + 1800.5,
            sondando=True,
        ),
    )
    store.salva_robots("https://www.olx.com.br", RobotsEmCache(("User-agent: *",), 1.0))
    conn.close()

    novo = abrir(caminho_banco)
    try:
        outro = SqliteHealthStore(novo)
        p = outro.pacer("www.olx.com.br")
        # D106 item 2: arredondado para cima; item 3: o piso do Crawl-delay não vai ao banco.
        assert (p.multiplicador, p.proxima_em, p.sucessos_seguidos, p.piso_s) == (
            2.0,
            T0.timestamp() + 31,
            1,
            None,
        )
        d = outro.disjuntor("olx-imoveis")
        assert (d.estado, d.falhas, d.aberturas, d.aberto_ate, d.sondando) == (
            "aberto",
            {"blocked": 1},
            2,
            T0.timestamp() + 1801,
            False,  # `sondando` é só da memória
        )
        assert outro.robots("https://www.olx.com.br") is None  # cache do robots: memória
        linha = novo.execute(
            "SELECT proxima_em, atualizado_em FROM dominio WHERE host = ?", ("www.olx.com.br",)
        ).fetchone()
        assert (linha["proxima_em"], linha["atualizado_em"]) == (
            "2026-12-07T12:00:31Z",
            "2026-12-07T12:00:00Z",
        )
    finally:
        novo.close()


def test_memoria_guarda_piso_e_sondando_na_mesma_instancia(
    conn: sqlite3.Connection, catalogo: dict[str, int]
) -> None:
    store = SqliteHealthStore(conn, agora=lambda: T0.timestamp())
    store.salva_pacer("www.olx.com.br", EstadoPacer(piso_s=9.0))
    assert store.pacer("www.olx.com.br").piso_s == 9.0
    store.salva_disjuntor("olx-imoveis", EstadoDisjuntor(estado="meio_aberto", sondando=True))
    assert store.disjuntor("olx-imoveis").sondando is True
    assert store.estado_saude == ESTADO_SAUDE_SQLITE == "sqlite"


def test_estado_padrao_sem_linha_no_banco(
    conn: sqlite3.Connection, catalogo: dict[str, int]
) -> None:
    store = SqliteHealthStore(conn)
    assert store.pacer("nao.existe.example") == EstadoPacer()
    assert store.disjuntor("olx-imoveis") == EstadoDisjuntor()
    assert conn.execute("SELECT COUNT(*) FROM dominio").fetchone()[0] == 2  # leitura não cria


def test_linha_de_dominio_e_criada_com_host_normalizado(
    conn: sqlite3.Connection, catalogo: dict[str, int]
) -> None:
    store = SqliteHealthStore(conn, agora=lambda: T0.timestamp())
    store.salva_pacer("CDN.Exemplo.COM.", EstadoPacer(multiplicador=1.5))
    assert store.pacer("cdn.exemplo.com").multiplicador == 1.5
    linha = conn.execute("SELECT * FROM dominio WHERE host = 'cdn.exemplo.com'").fetchone()
    assert (linha["multiplicador"], linha["proxima_em"], linha["sequencia_ok"]) == (1.5, None, 0)
    assert normaliza_host("bücher.example") == "xn--bcher-kva.example"
    with pytest.raises(ValueError, match="host inválido"):
        normaliza_host("a..b")


def test_disjuntor_de_fonte_fora_do_catalogo_e_recusado(conn: sqlite3.Connection) -> None:
    store = SqliteHealthStore(conn)
    with pytest.raises(LookupError, match="não está no catálogo"):
        store.salva_disjuntor("fantasma", EstadoDisjuntor())


def test_conclui_requisicao_grava_uma_linha_e_registra_nao(
    conn: sqlite3.Connection, catalogo: dict[str, int]
) -> None:
    store = SqliteHealthStore(conn)
    em = T0.timestamp() + 0.4
    store.registra_requisicao("olx-imoveis", "www.olx.com.br", em)
    assert conn.execute("SELECT COUNT(*) FROM requisicao_log").fetchone()[0] == 0
    assert store.requisicoes_desde("www.olx.com.br", em - 1) == 1
    store.conclui_requisicao("olx-imoveis", _requisicao(em))
    store.conclui_requisicao("olx-imoveis", _requisicao(em, tipo="network", status=None))
    linhas = conn.execute("SELECT * FROM requisicao_log ORDER BY id").fetchall()
    assert [(r["em"], r["tipo"], r["status_http"]) for r in linhas] == [
        ("2026-12-07T12:00:01Z", "ok", 200),
        ("2026-12-07T12:00:01Z", "network", None),
    ]
    r = linhas[0]
    assert (r["fonte_id"], r["duracao_ms"], r["bytes"], r["tentativa"]) == (
        catalogo["olx-imoveis"],
        120,
        10,
        1,
    )
    assert (r["espera_s"], r["multiplicador"]) == (7.25, 1.5)
    with pytest.raises(ValueError, match="tipo de requisição"):
        store.conclui_requisicao("olx-imoveis", _requisicao(em, tipo="outro"))


# ---------------------------------------------------------------- execução com o store


def test_execucao_grava_requisicao_log_sem_duplicar(
    conn: sqlite3.Connection, novo_livros: NovoLivros, livros: VerticalRegistrada
) -> None:
    mon = novo_livros(("loja-a", "loja-b"))
    a = FakeFetcher({URL_A: pagina(1, 2)})
    b = FakeFetcher(
        {"https://b.example/livros/ficcao": "erro"}, status=500
    )  # server_error: retentado 2 vezes (3 requisições)
    resumo = executar_monitoramento(
        conn,
        mon,
        origem="manual",
        agora=T0,
        fetcher_por_fonte={"loja-a": a, "loja-b": b},
        vertical=livros,
        clock=lambda: T0,
        relogio=RelogioFalso(),
        rng=Random(1),  # noqa: S311
    )
    assert resumo.status == "falha"
    feitas = len(a.calls) + len(b.calls)
    assert feitas == 4
    # D109 item 4: uma linha por requisição, gravada durante a run; nenhuma do fim da run.
    por_fonte = {
        r["slug"]: r["n"]
        for r in conn.execute(
            "SELECT f.slug, COUNT(*) AS n FROM requisicao_log l JOIN fonte f ON f.id = l.fonte_id"
            " GROUP BY f.slug"
        )
    }
    assert por_fonte == {"loja-a": 1, "loja-b": 3}
    estat = json.loads(
        conn.execute("SELECT estatisticas_json FROM verificacao").fetchone()["estatisticas_json"]
    )
    assert estat["fontes"]["loja-a"]["estado_saude"] == "sqlite"  # D106 item 5
    # O disjuntor da loja-b foi gravado pelo store (uma falha por tentativa; limite 4).
    saude_b = conn.execute(
        "SELECT s.* FROM fonte_saude s JOIN fonte f ON f.id = s.fonte_id WHERE f.slug = 'loja-b'"
    ).fetchone()
    assert (saude_b["estado"], json.loads(saude_b["falhas_json"])) == (
        "fechado",
        {"server_error": 3},
    )
    assert (saude_b["ultimo_tipo"], saude_b["ultima_falha_em"]) == (
        "server_error",
        "2026-12-07T12:00:00Z",
    )
    dom = conn.execute("SELECT * FROM dominio WHERE host = 'a.example'").fetchone()
    assert dom["proxima_em"] is not None and dom["sequencia_ok"] == 1


def _bloqueia(
    conn: sqlite3.Connection,
    mon: int,
    livros: VerticalRegistrada,
    minutos: int,
    relogio: RelogioFalso,
) -> FakeFetcher:
    fetcher = FakeFetcher({URL_A: "bloqueado"}, status=403)
    executar_monitoramento(
        conn,
        mon,
        origem="agendada",
        agora=T0 + timedelta(minutes=minutos),
        fetcher=fetcher,
        vertical=livros,
        clock=lambda: T0 + timedelta(minutes=minutos),
        relogio=relogio,
        rng=Random(1),  # noqa: S311
    )
    return fetcher


def test_disjuntor_aberto_sobrevive_ao_reinicio_e_grava_pulada(
    conn: sqlite3.Connection,
    caminho_banco: Path,
    novo_livros: NovoLivros,
    livros: VerticalRegistrada,
) -> None:
    mon = novo_livros()
    ok = executar_monitoramento(
        conn,
        mon,
        origem="agendada",
        agora=T0,
        fetcher=FakeFetcher({URL_A: pagina(1, 2)}),
        vertical=livros,
        clock=lambda: T0,
        relogio=RelogioFalso(T0),
    )
    assert ok.status == "ok"
    presenca_antes = [tuple(r) for r in conn.execute("SELECT * FROM presenca ORDER BY anuncio_id")]
    # Dois 403 seguidos abrem o disjuntor (limite `blocked` 2, S2 5.1).
    _bloqueia(conn, mon, livros, 10, RelogioFalso(T0 + timedelta(minutes=10)))
    _bloqueia(conn, mon, livros, 20, RelogioFalso(T0 + timedelta(minutes=20)))
    falha_antes = obter_monitoramento(conn, mon).ultima_falha_em  # type: ignore[union-attr]
    saude = conn.execute(
        "SELECT * FROM fonte_saude s JOIN fonte f ON f.id = s.fonte_id WHERE f.slug = 'loja-a'"
    ).fetchone()
    assert saude["estado"] == "aberto" and saude["aberto_ate"] is not None
    logs_antes = conn.execute("SELECT COUNT(*) FROM requisicao_log").fetchone()[0]
    conn.close()

    # "Reinício": conexão e store novos; o disjuntor vem do banco.
    novo = abrir(caminho_banco)
    try:
        fetcher = FakeFetcher({URL_A: pagina(1, 2)})
        momento = T0 + timedelta(minutes=30)
        resumo = executar_monitoramento(
            novo,
            mon,
            origem="agendada",
            agora=momento,
            fetcher=fetcher,
            vertical=livros,
            clock=lambda: momento,
            relogio=RelogioFalso(momento),
        )
        # D108 item 4: gravada como `pulada`, sem requisição, sem contar falha, sem presença.
        assert resumo.status == "pulada"
        assert fetcher.calls == []
        assert novo.execute("SELECT COUNT(*) FROM requisicao_log").fetchone()[0] == logs_antes
        assert [
            tuple(r) for r in novo.execute("SELECT * FROM presenca ORDER BY anuncio_id")
        ] == presenca_antes
        m = obter_monitoramento(novo, mon)
        assert m is not None and m.ultima_falha_em == falha_antes
        linha = novo.execute(
            "SELECT status, finalizada_em FROM verificacao WHERE id = ?", (resumo.verificacao_id,)
        ).fetchone()
        assert (linha["status"], linha["finalizada_em"]) == ("pulada", iso_z(momento))
        depois = novo.execute(
            "SELECT * FROM fonte_saude s JOIN fonte f ON f.id = s.fonte_id WHERE f.slug = 'loja-a'"
        ).fetchone()
        assert (depois["estado"], depois["aberturas"], depois["ultima_falha_em"]) == (
            "aberto",
            saude["aberturas"],
            saude["ultima_falha_em"],
        )
    finally:
        novo.close()


async def test_duas_execucoes_no_mesmo_processo_respeitam_o_espacamento(
    conn: sqlite3.Connection, novo_livros: NovoLivros, livros: VerticalRegistrada
) -> None:
    """Issue 25 reinterpretada (D107 item 2): no mesmo laço, com o store compartilhado."""
    m1, m2 = novo_livros(), novo_livros()
    relogio = RelogioFalso()
    store = SqliteHealthStore(conn, agora=relogio.agora)
    fetcher = FakeFetcher({URL_A: pagina(1)})
    resumos = await asyncio.gather(
        *(
            executar_monitoramento_async(
                conn,
                m,
                origem="agendada",
                agora=T0,
                fetcher=fetcher,
                vertical=livros,
                clock=lambda: T0,
                relogio=relogio,
                rng=Random(7),  # noqa: S311
                store=store,
            )
            for m in (m1, m2)
        )
    )
    assert [r.status for r in resumos] == ["ok", "ok"]
    assert fetcher.calls == [URL_A, URL_A]
    ems = [
        datetime.strptime(r["em"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
        for r in conn.execute("SELECT em FROM requisicao_log ORDER BY id")
    ]
    esperas = [r["espera_s"] for r in conn.execute("SELECT espera_s FROM requisicao_log")]
    # min_delay_s padrão 7 s (S2 4.1): a segunda esperou a primeira.
    assert (ems[1] - ems[0]).total_seconds() >= 7
    assert esperas[0] == 0 and esperas[1] >= 7


def test_ultima_verificacao_id_da_presenca_so_avanca(
    conn: sqlite3.Connection, mon: int, item: Callable[..., dict[str, object]]
) -> None:
    """D107 item 4: uma verificação mais antiga que termina depois não faz o id voltar."""
    v1 = iniciar_verificacao(conn, mon, origem="agendada", agora=T0)
    v2 = iniciar_verificacao(conn, mon, origem="manual", agora=T0)
    it = dict(item("1"), coletado_em=iso_z(T0))
    for vid in (v2, v1):
        registrar_verificacao(
            conn,
            mon,
            [ResultadoFonte("olx-imoveis", "ok", "completed", {}, [it])],
            origem="manual",
            agora=T0,
            verificacao_id=vid,
        )
    linha = conn.execute("SELECT ultima_verificacao_id FROM presenca").fetchone()
    assert linha[0] == v2 > v1
