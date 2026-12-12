"""Agendador (D107, D108): gatilhos em datas fixas, reconciliação e função do job com falsos.

Nenhum teste espera o relógio real (D108 item 10): o escalonador é um falso que só guarda os
jobs, ou o ``AsyncIOScheduler`` real sem disparar nada; o relógio é injetado.
"""

from __future__ import annotations

import asyncio
import sqlite3
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from random import Random
from typing import Any

import pytest
from scraper_engine import FakeFetcher, MemoriaHealthStore, VerticalRegistrada
from scraper_platform.agendador import (
    JOB_DEFAULTS,
    JOB_RECONCILIAR,
    JOB_RETENCAO,
    Agendador,
    Assinatura,
    BancoNaoMigradoError,
    MonitoramentoArquivadoError,
    MonitoramentoEmExecucaoError,
    confere_banco_migrado,
    criar_escalonador,
    job_id,
    rodar_agendador,
)
from scraper_platform.config import Config
from scraper_platform.db import abrir
from scraper_platform.store import (
    ResumoVerificacao,
    SqliteHealthStore,
    atualizar_monitoramento,
    excluir_monitoramento,
    iniciar_verificacao,
)
from scraper_platform.tempo import iso_z

T0 = datetime(2026, 12, 7, 12, 0, 0, tzinfo=UTC)
URL_A = "https://a.example/livros/ficcao"
NovoLivros = Callable[..., int]
PAGINA = (
    '<html><body><script>self.__next_f.push([1,"{\\"page\\":{\\"totalBooks\\":1,'
    '\\"books\\":[{\\"bookId\\":1,\\"title\\":\\"Livro 1\\"}]}}"])</script></body></html>'
)


def em(minutos: float) -> datetime:
    return T0 + timedelta(minutes=minutos)


class EscalonadorFalso:
    """Guarda os jobs como o ``AsyncIOScheduler`` os receberia; nunca dispara."""

    def __init__(self) -> None:
        self.jobs: dict[str, dict[str, Any]] = {}

    def add_job(self, func: Callable[..., Any], trigger: Any, **opcoes: Any) -> None:
        if opcoes["id"] in self.jobs and not opcoes.get("replace_existing"):
            raise AssertionError(f"job repetido: {opcoes['id']}")
        self.jobs[opcoes["id"]] = {"func": func, "trigger": trigger, **opcoes}

    def remove_job(self, job_id: str) -> None:
        if job_id not in self.jobs:
            raise KeyError(job_id)
        del self.jobs[job_id]

    def monitoramentos(self) -> list[str]:
        return sorted(j for j in self.jobs if j.startswith("monitoramento:"))


class ExecutarFalso:
    """Substitui ``executar_monitoramento_async``; pode segurar a execução num ``Event``."""

    def __init__(self) -> None:
        self.chamadas: list[dict[str, Any]] = []
        self.segura: asyncio.Event | None = None
        self.erro: BaseException | None = None

    async def __call__(self, conn: sqlite3.Connection, mon_id: int, **kw: Any) -> ResumoVerificacao:
        self.chamadas.append({"mon": mon_id, **kw})
        if self.segura is not None:
            await self.segura.wait()
        if self.erro is not None:
            raise self.erro
        return ResumoVerificacao(mon_id, "ok", False, 1, 0, 0, 0, 0, 0, 0, 0, 0, {})


@pytest.fixture
def relogio_agora() -> list[datetime]:
    return [em(0)]


@pytest.fixture
def esc() -> EscalonadorFalso:
    return EscalonadorFalso()


@pytest.fixture
def executar() -> ExecutarFalso:
    return ExecutarFalso()


@pytest.fixture
def ag(
    conn: sqlite3.Connection,
    esc: EscalonadorFalso,
    executar: ExecutarFalso,
    relogio_agora: list[datetime],
) -> Agendador:
    return Agendador(
        conn,
        esc,
        store=MemoriaHealthStore(),
        agora=lambda: relogio_agora[0],
        executar=executar,
    )


# ---------------------------------------------------------------- gatilho (datas fixas)


def test_intervalo_ancorado_em_criado_em() -> None:
    a = Assinatura(60, None, "2026-12-07T12:10:00Z")
    assert not a.diario
    assert a.proximo_disparo(em(0)) == em(10)
    assert a.proximo_disparo(em(30)) == em(70)
    assert a.proximo_disparo(em(70)) == em(70)
    assert a.ultimo_disparo_previsto(em(0)) is None  # antes de existir
    assert a.ultimo_disparo_previsto(em(30)) == em(10)
    assert a.ultimo_disparo_previsto(em(130)) == em(130)
    assert Assinatura(5, None, "2026-12-07T12:00:00Z").proximo_disparo(em(7)) == em(10)


def test_diario_em_hora_utc() -> None:
    # 1440 min: todo dia em hora_diario_min (UTC, D38/D108 item 1); 600 = 10:00 UTC.
    a = Assinatura(1440, 600, "2026-12-01T00:00:00Z")
    assert a.diario
    assert a.proximo_disparo(datetime(2026, 12, 7, 9, 0, tzinfo=UTC)) == datetime(
        2026, 12, 7, 10, 0, tzinfo=UTC
    )
    assert a.proximo_disparo(datetime(2026, 12, 7, 10, 0, 1, tzinfo=UTC)) == datetime(
        2026, 12, 8, 10, 0, tzinfo=UTC
    )
    assert a.ultimo_disparo_previsto(datetime(2026, 12, 7, 9, 0, tzinfo=UTC)) == datetime(
        2026, 12, 6, 10, 0, tzinfo=UTC
    )
    assert a.ultimo_disparo_previsto(datetime(2026, 12, 7, 10, 0, tzinfo=UTC)) == datetime(
        2026, 12, 7, 10, 0, tzinfo=UTC
    )
    # Criado depois do horário de hoje: o disparo de hoje não era previsto.
    b = Assinatura(1440, 600, "2026-12-07T11:00:00Z")
    assert b.ultimo_disparo_previsto(datetime(2026, 12, 7, 12, 0, tzinfo=UTC)) is None
    # Virada de ano e de mês, sempre em UTC (sem IMOVEIS_TZ, D108 item 1).
    c = Assinatura(1440, 1439, "2026-01-01T00:00:00Z")
    assert c.proximo_disparo(datetime(2026, 12, 31, 23, 59, 30, tzinfo=UTC)) == datetime(
        2027, 1, 1, 23, 59, tzinfo=UTC
    )


def test_hora_diaria_ignorada_fora_da_frequencia_diaria(
    conn: sqlite3.Connection, novo_livros: NovoLivros, ag: Agendador, esc: EscalonadorFalso
) -> None:
    mon = novo_livros(frequencia_min=120, hora_diario_min=600)
    ag.reconciliar()
    gatilho = esc.jobs[job_id(mon)]["trigger"]
    assert gatilho.get_next_fire_time(None, em(1)) == em(120)


# ---------------------------------------------------------------- reconciliação


def test_reconciliacao_cria_troca_e_remove(
    conn: sqlite3.Connection,
    novo_livros: NovoLivros,
    ag: Agendador,
    esc: EscalonadorFalso,
    relogio_agora: list[datetime],
) -> None:
    m1, m2, m3 = novo_livros(), novo_livros(), novo_livros()
    atualizar_monitoramento(conn, m3, estado="pausado", agora=em(0))
    r = ag.reconciliar()
    assert (r.criados, r.trocados, r.removidos) == ([m1, m2], [], [])
    assert esc.monitoramentos() == [job_id(m1), job_id(m2)]
    job = esc.jobs[job_id(m1)]
    assert {k: job[k] for k in JOB_DEFAULTS} == dict(JOB_DEFAULTS)  # D108 item 2
    assert job["args"] == (m1,) and job["func"] == ag.disparar

    # Sem mudança: nada a fazer.
    r = ag.reconciliar()
    assert (r.criados, r.trocados, r.removidos) == ([], [], [])

    # A API (S8) só escreve no banco; a reconciliação percebe.
    atualizar_monitoramento(conn, m1, frequencia_min=30, agora=em(1))
    atualizar_monitoramento(conn, m2, estado="arquivado", agora=em(1))
    atualizar_monitoramento(conn, m3, estado="ativo", agora=em(1))
    r = ag.reconciliar()
    assert (r.criados, r.trocados, r.removidos) == ([m3], [m1], [m2])
    assert esc.monitoramentos() == [job_id(m1), job_id(m3)]
    assert esc.jobs[job_id(m1)]["trigger"].get_next_fire_time(None, em(1)) == em(30)

    excluir_monitoramento(conn, m3)
    esc.remove_job(job_id(m1))  # job sumido do escalonador não derruba a reconciliação
    atualizar_monitoramento(conn, m1, estado="pausado", agora=em(2))
    r = ag.reconciliar()
    assert (r.criados, r.trocados, r.removidos) == ([], [], [m1, m3])
    assert esc.monitoramentos() == []


def test_atrasado_roda_uma_vez_na_subida(
    conn: sqlite3.Connection,
    novo_livros: NovoLivros,
    ag: Agendador,
    esc: EscalonadorFalso,
    relogio_agora: list[datetime],
) -> None:
    sem_execucao = novo_livros()
    ja_rodou = novo_livros()
    iniciar_verificacao(conn, ja_rodou, origem="agendada", agora=em(60))
    diario_velho = novo_livros(frequencia_min=1440, hora_diario_min=10 * 60)  # 10:00 UTC
    relogio_agora[0] = em(90)  # 13:30: previsto às 13:00 para os de 60 min
    ag.reconciliar()
    # D108 item 2: o atrasado vira o primeiro `next_run_time` (o APScheduler roda na hora).
    assert esc.jobs[job_id(sem_execucao)]["next_run_time"] == em(60)
    assert "next_run_time" not in esc.jobs[job_id(ja_rodou)]
    # Diário perdido há mais de `misfire_grace_time` (10:00 de ontem e a criação é de 12:00):
    # espera o próximo.
    assert "next_run_time" not in esc.jobs[job_id(diario_velho)]


def test_atrasado_fora_da_tolerancia_nao_roda(
    conn: sqlite3.Connection,
    novo_livros: NovoLivros,
    ag: Agendador,
    esc: EscalonadorFalso,
    relogio_agora: list[datetime],
) -> None:
    mon = novo_livros(frequencia_min=1440, hora_diario_min=12 * 60 + 30)  # 12:30 UTC
    relogio_agora[0] = em(30 + 61)  # 13:31: o de 12:30 passou há 61 min
    ag.reconciliar()
    assert "next_run_time" not in esc.jobs[job_id(mon)]
    relogio_agora[0] = em(30 + 59)
    outro = novo_livros(frequencia_min=1440, hora_diario_min=12 * 60 + 30)
    ag.reconciliar()
    assert esc.jobs[job_id(outro)]["next_run_time"] == em(30)


def test_subida_fecha_orfas_e_cria_jobs_fixos(
    conn: sqlite3.Connection,
    novo_livros: NovoLivros,
    ag: Agendador,
    esc: EscalonadorFalso,
) -> None:
    mon = novo_livros()
    vid = iniciar_verificacao(conn, mon, origem="agendada", agora=em(0))
    r = ag.iniciar()
    assert r.criados == [mon]
    linha = conn.execute("SELECT status, finalizada_em FROM verificacao WHERE id = ?", (vid,))
    assert tuple(linha.fetchone()) == ("falha", iso_z(em(0)))  # D107 item 6
    assert esc.jobs[JOB_RECONCILIAR]["trigger"].interval == timedelta(seconds=60)  # item 5
    retencao = esc.jobs[JOB_RETENCAO]["trigger"]
    assert retencao.get_next_fire_time(None, em(0)) == datetime(2026, 12, 8, 3, 0, tzinfo=UTC)


# ---------------------------------------------------------------- função do job


async def test_disparo_de_pausado_ou_arquivado_nao_roda_nem_grava(
    conn: sqlite3.Connection, novo_livros: NovoLivros, ag: Agendador, executar: ExecutarFalso
) -> None:
    pausado, arquivado = novo_livros(), novo_livros()
    atualizar_monitoramento(conn, pausado, estado="pausado", agora=em(0))
    atualizar_monitoramento(conn, arquivado, estado="arquivado", agora=em(0))
    assert await ag.disparar(pausado) is None
    assert await ag.disparar(arquivado) is None
    assert await ag.disparar(999) is None  # excluído entre a reconciliação e o disparo
    assert executar.chamadas == []
    assert conn.execute("SELECT COUNT(*) FROM verificacao").fetchone()[0] == 0


async def test_disparo_de_ativo_usa_o_store_compartilhado(
    conn: sqlite3.Connection,
    novo_livros: NovoLivros,
    ag: Agendador,
    executar: ExecutarFalso,
    relogio_agora: list[datetime],
) -> None:
    mon = novo_livros()
    relogio_agora[0] = em(60)
    resumo = await ag.disparar(mon)
    assert resumo is not None and resumo.status == "ok"
    [chamada] = executar.chamadas
    assert (chamada["mon"], chamada["origem"], chamada["agora"]) == (mon, "agendada", em(60))
    assert chamada["store"] is ag.store


async def test_execucao_manual_concorrente_e_recusada(
    conn: sqlite3.Connection, novo_livros: NovoLivros, ag: Agendador, executar: ExecutarFalso
) -> None:
    mon = novo_livros()
    executar.segura = asyncio.Event()
    primeira = asyncio.create_task(ag.executar_manual(mon))
    await asyncio.sleep(0)  # deixa a primeira entrar (o laço, não o relógio)
    assert ag.em_execucao(mon)
    with pytest.raises(MonitoramentoEmExecucaoError):
        await ag.executar_manual(mon)
    assert await ag.disparar(mon) is None  # o agendado também não entra em paralelo
    assert len(executar.chamadas) == 1
    executar.segura.set()
    assert (await primeira).status == "ok"
    assert not ag.em_execucao(mon)
    executar.segura = None
    await ag.executar_manual(mon)  # terminou: libera
    assert [c["origem"] for c in executar.chamadas] == ["manual", "manual"]


async def test_execucao_manual_de_pausado_e_permitida(
    conn: sqlite3.Connection, novo_livros: NovoLivros, ag: Agendador, executar: ExecutarFalso
) -> None:
    mon = novo_livros()
    atualizar_monitoramento(conn, mon, estado="pausado", agora=em(0))
    await ag.executar_manual(mon)
    assert [c["origem"] for c in executar.chamadas] == ["manual"]


async def test_execucao_manual_de_arquivado_e_recusada(
    conn: sqlite3.Connection, novo_livros: NovoLivros, ag: Agendador, executar: ExecutarFalso
) -> None:
    mon = novo_livros()
    atualizar_monitoramento(conn, mon, estado="arquivado", agora=em(0))
    with pytest.raises(MonitoramentoArquivadoError):
        await ag.executar_manual(mon)
    assert executar.chamadas == []


async def test_erro_no_disparo_nao_derruba_o_agendador_e_solta_a_trava(
    conn: sqlite3.Connection, novo_livros: NovoLivros, ag: Agendador, executar: ExecutarFalso
) -> None:
    mon = novo_livros()
    executar.erro = RuntimeError("bug numa fonte")
    assert await ag.disparar(mon) is None
    assert not ag.em_execucao(mon)
    with pytest.raises(RuntimeError, match="bug numa fonte"):
        await ag.executar_manual(mon)  # no manual, a exceção sobe para quem chamou
    assert not ag.em_execucao(mon)


async def test_disparo_real_grava_agendada_e_sem_fonte_ativa_nao_grava(
    conn: sqlite3.Connection,
    novo_livros: NovoLivros,
    livros: VerticalRegistrada,
    esc: EscalonadorFalso,
) -> None:
    """Com o executor de verdade (sem rede): ``origem='agendada'`` e D105 item 5."""
    mon = novo_livros()

    class Relogio:
        t = em(0).timestamp()

        def agora(self) -> float:
            return self.t

        async def dormir(self, s: float) -> None:
            self.t += s

    relogio = Relogio()
    ag = Agendador(
        conn,
        esc,
        store=SqliteHealthStore(conn, agora=relogio.agora),
        agora=lambda: em(0),
        opcoes_execucao={
            "fetcher": FakeFetcher({URL_A: PAGINA}),
            "vertical": livros,
            "clock": lambda: em(0),
            "relogio": relogio,
            "rng": Random(1),  # noqa: S311
        },
    )
    resumo = await ag.disparar(mon)
    assert resumo is not None and (resumo.status, resumo.itens_validos) == ("ok", 1)
    linha = conn.execute("SELECT origem FROM verificacao").fetchone()
    assert linha["origem"] == "agendada"
    assert conn.execute("SELECT COUNT(*) FROM requisicao_log").fetchone()[0] == 1

    conn.execute("UPDATE fonte SET ativa = 0")
    assert await ag.disparar(mon) is None
    assert conn.execute("SELECT COUNT(*) FROM verificacao").fetchone()[0] == 1


# ---------------------------------------------------------------- retenção


def test_retencao_poda_e_faz_manutencao(
    conn: sqlite3.Connection, novo_livros: NovoLivros, ag: Agendador
) -> None:
    novo_livros()
    conn.execute(
        "INSERT INTO requisicao_log (em, fonte_id, tipo, tentativa) VALUES"
        " (?, (SELECT id FROM fonte WHERE slug = 'loja-a'), 'ok', 1)",
        (iso_z(em(0) - timedelta(days=31)),),
    )
    r = ag.reter()
    assert (r.anuncios, r.eventos, r.requisicoes) == (0, 0, 1)
    assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"


# ---------------------------------------------------------------- APScheduler de verdade


def test_jobs_no_asyncioscheduler_real(
    conn: sqlite3.Connection, novo_livros: NovoLivros, relogio_agora: list[datetime]
) -> None:
    """O falso não esconde incompatibilidade: o mesmo fluxo com o escalonador real, parado."""
    m1 = novo_livros()
    esc = criar_escalonador()
    ag = Agendador(conn, esc, agora=lambda: relogio_agora[0], executar=ExecutarFalso())
    ag.iniciar()
    ids = sorted(j.id for j in esc.get_jobs())
    assert ids == sorted([JOB_RECONCILIAR, JOB_RETENCAO, job_id(m1)])
    job = esc.get_job(job_id(m1))
    assert (job.coalesce, job.max_instances, job.misfire_grace_time) == (True, 1, 3600)
    atualizar_monitoramento(conn, m1, estado="pausado", agora=em(1))
    ag.reconciliar()
    assert esc.get_job(job_id(m1)) is None


def test_banco_nao_migrado_e_recusado(tmp_path: Path) -> None:
    c = abrir(tmp_path / "vazio.db")
    try:
        with pytest.raises(BancoNaoMigradoError, match="scraper-platform migrar"):
            confere_banco_migrado(c)
    finally:
        c.close()


async def test_processo_sobe_e_para(caminho_banco: Path, conn: sqlite3.Connection) -> None:
    """``rodar_agendador`` com banco migrado e sem monitoramentos: sobe e para na hora."""
    parar = asyncio.Event()
    parar.set()
    await rodar_agendador(Config(db_path=caminho_banco), parar=parar)
    await asyncio.sleep(0)  # deixa o shutdown agendado pelo APScheduler rodar
