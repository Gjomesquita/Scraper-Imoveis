"""Agendador de monitoramentos (S7): um processo, um laço de eventos (D107), APScheduler 3 (D108).

- **Gatilho** (D108 item 1): frequência de 1440 min = todo dia em ``hora_diario_min`` (UTC, D38);
  outras frequências = intervalo ancorado em ``criado_em``.
- **Atrasos** (item 2): ``coalesce``, ``max_instances=1`` e ``misfire_grace_time=3600``. Como os
  jobs ficam em memória, o "atrasado roda uma vez na subida" é feito aqui: ao criar o job, se o
  último disparo previsto ficou sem verificação e está dentro da tolerância, ele é o primeiro
  ``next_run_time``.
- **Disparo** (item 3): pausado ou arquivado não roda nem grava; monitoramento sem fonte ativa
  também não grava (D105 item 5). Disjuntor aberto segue o caminho normal e grava ``pulada``
  (item 4; quem faz é o motor com o ``HealthStore`` da plataforma).
- **Reconciliação** (item 5): a cada 60 s a tabela ``monitoramento`` é relida e os jobs são
  criados, trocados ou removidos. A API (S8) só escreve no banco.
- **Retenção** (item 6): todo dia às 03:00 UTC, seguida de ``wal_checkpoint(TRUNCATE)`` e
  ``optimize``.
- **Trava por monitoramento** (D107 item 3): uma execução manual enquanto o mesmo monitoramento
  roda é recusada (``MonitoramentoEmExecucaoError``); um disparo agendado nessa hora é ignorado.
- ``encerrar_verificacoes_orfas`` roda só na subida (D107 item 6).
- **Notificação** (D124 item 2): depois de cada execução que gravou a verificação (agendada ou
  manual), o ``Notificador`` manda uma notificação das novidades do monitoramento; erro dele
  nunca derruba a execução. A busca avulsa não notifica.

Todos os jobs são corrotinas no mesmo laço: a conexão SQLite e o ``HealthStore`` são usados só
por ele (D107 item 1). Os testes injetam o escalonador, o relógio e a função de execução
(D108 item 10).
"""

from __future__ import annotations

import asyncio
import logging
import sqlite3
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol

from apscheduler.schedulers.asyncio import AsyncIOScheduler  # type: ignore[import-untyped]
from apscheduler.triggers.cron import CronTrigger  # type: ignore[import-untyped]
from apscheduler.triggers.interval import IntervalTrigger  # type: ignore[import-untyped]
from scraper_engine import HealthStore

from scraper_platform.config import Config
from scraper_platform.db import abrir, listar_migracoes, versao_atual
from scraper_platform.executor import (
    SemFonteAtivaError,
    executar_busca_avulsa_async,
    executar_monitoramento_async,
)
from scraper_platform.notificacoes import Notificador
from scraper_platform.store import (
    Monitoramento,
    ResultadoFonte,
    ResultadoRetencao,
    ResumoVerificacao,
    SqliteHealthStore,
    aplicar_retencao,
    encerrar_verificacoes_orfas,
    listar_monitoramentos,
    obter_monitoramento,
)
from scraper_platform.tempo import agora_utc

log = logging.getLogger("scraper_platform.agendador")

#: Frequência que vira gatilho diário (D108 item 1).
FREQUENCIA_DIARIA_MIN = 1440
#: Opções de todo job de monitoramento (D108 item 2).
MISFIRE_GRACE_S = 3600
JOB_DEFAULTS: Mapping[str, Any] = {
    "coalesce": True,
    "max_instances": 1,
    "misfire_grace_time": MISFIRE_GRACE_S,
}
#: Período da reconciliação com a tabela (D108 item 5).
RECONCILIACAO_S = 60
#: Horário da retenção, UTC (D108 item 6).
RETENCAO_HORA_UTC = 3
RETENCAO_MINUTO_UTC = 0

JOB_RECONCILIAR = "reconciliar"
JOB_RETENCAO = "retencao"
_PREFIXO = "monitoramento:"

Executar = Callable[..., Awaitable[ResumoVerificacao]]
Buscar = Callable[..., Awaitable[list[ResultadoFonte]]]


class MonitoramentoEmExecucaoError(RuntimeError):
    """O monitoramento já está rodando neste processo (D107 item 3)."""


class MonitoramentoArquivadoError(RuntimeError):
    """Execução manual de monitoramento arquivado é recusada (D110 item 4)."""


class Escalonador(Protocol):
    """O pedaço do ``AsyncIOScheduler`` que o agendador usa (os testes passam um falso)."""

    def add_job(self, func: Callable[..., Any], trigger: Any, **opcoes: Any) -> Any: ...
    def remove_job(self, job_id: str) -> None: ...


def job_id(monitoramento_id: int) -> str:
    return f"{_PREFIXO}{monitoramento_id}"


def _de_iso(texto: str) -> datetime:
    return datetime.strptime(texto, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)


# ---------------------------------------------------------------------------------- gatilho


@dataclass(frozen=True)
class Assinatura:
    """O que define o gatilho de um monitoramento; mudou, o job é trocado."""

    frequencia_min: int
    hora_diario_min: int | None
    criado_em: str

    @classmethod
    def de(cls, mon: Monitoramento) -> Assinatura:
        diario = mon.frequencia_min == FREQUENCIA_DIARIA_MIN
        return cls(mon.frequencia_min, mon.hora_diario_min if diario else None, mon.criado_em)

    @property
    def diario(self) -> bool:
        return self.frequencia_min == FREQUENCIA_DIARIA_MIN

    def gatilho(self) -> Any:
        """``CronTrigger`` diário em UTC ou ``IntervalTrigger`` ancorado em ``criado_em``."""
        if self.diario:
            hora, minuto = divmod(self.hora_diario_min or 0, 60)
            return CronTrigger(hour=hora, minute=minuto, timezone=UTC)
        return IntervalTrigger(
            minutes=self.frequencia_min, start_date=_de_iso(self.criado_em), timezone=UTC
        )

    def proximo_disparo(self, agora: datetime) -> datetime | None:
        """Próximo disparo a partir de ``agora`` (inclusive), calculado pelo próprio gatilho."""
        proximo: datetime | None = self.gatilho().get_next_fire_time(None, agora)
        return proximo

    def ultimo_disparo_previsto(self, agora: datetime) -> datetime | None:
        """Último instante de disparo ``<= agora`` e não anterior a ``criado_em`` (ou nada)."""
        criado = _de_iso(self.criado_em)
        if agora < criado:
            return None
        if self.diario:
            hora, minuto = divmod(self.hora_diario_min or 0, 60)
            hoje = agora.astimezone(UTC).replace(hour=hora, minute=minuto, second=0, microsecond=0)
            previsto = hoje if hoje <= agora else hoje - timedelta(days=1)
            return previsto if previsto >= criado else None
        passo = timedelta(minutes=self.frequencia_min)
        return criado + passo * ((agora - criado) // passo)


# ---------------------------------------------------------------------------------- agendador


@dataclass
class Reconciliacao:
    criados: list[int] = field(default_factory=list)
    trocados: list[int] = field(default_factory=list)
    removidos: list[int] = field(default_factory=list)


class Agendador:
    """Liga a tabela ``monitoramento`` ao escalonador e executa os monitoramentos.

    ``executar`` é ``executar_monitoramento_async`` (os testes passam um falso);
    ``opcoes_execucao`` vai junto em cada chamada (``fetcher``, ``relogio``, ``rng``...).
    ``store`` é o ``HealthStore`` compartilhado por todas as execuções do laço (D107); sem ele,
    um ``SqliteHealthStore`` sobre ``conn``. ``notificador`` (D124) é chamado depois de cada
    execução que gravou a verificação; sem ele, nada é notificado.
    """

    def __init__(
        self,
        conn: sqlite3.Connection,
        escalonador: Escalonador,
        *,
        store: HealthStore | None = None,
        agora: Callable[[], datetime] = agora_utc,
        executar: Executar = executar_monitoramento_async,
        buscar: Buscar = executar_busca_avulsa_async,
        opcoes_execucao: Mapping[str, Any] | None = None,
        notificador: Notificador | None = None,
    ) -> None:
        self.conn = conn
        self.notificador = notificador
        self.escalonador = escalonador
        self.store: HealthStore = store if store is not None else SqliteHealthStore(conn)
        self.agora = agora
        self._executar = executar
        self._buscar = buscar
        self._opcoes = dict(opcoes_execucao or {})
        self._assinaturas: dict[int, Assinatura] = {}
        self._em_execucao: set[int] = set()
        #: Execuções manuais em segundo plano (referência para o laço não as coletar).
        self._tarefas: set[asyncio.Task[ResumoVerificacao | None]] = set()

    # ------------------------------------------------------------ subida

    def iniciar(self) -> Reconciliacao:
        """Subida do processo: fecha órfãs (D107 item 6), cria os jobs e os fixos."""
        orfas = encerrar_verificacoes_orfas(self.conn, agora=self.agora())
        if orfas:
            log.warning("%d verificação(ões) órfã(s) fechada(s) como falha", orfas)
        r = self.reconciliar()
        self.escalonador.add_job(
            self._job_reconciliar,
            IntervalTrigger(seconds=RECONCILIACAO_S, timezone=UTC),
            id=JOB_RECONCILIAR,
            replace_existing=True,
            coalesce=True,
            max_instances=1,
        )
        self.escalonador.add_job(
            self._job_retencao,
            CronTrigger(hour=RETENCAO_HORA_UTC, minute=RETENCAO_MINUTO_UTC, timezone=UTC),
            id=JOB_RETENCAO,
            replace_existing=True,
            **JOB_DEFAULTS,
        )
        return r

    # ------------------------------------------------------------ reconciliação

    def reconciliar(self) -> Reconciliacao:
        """Deixa os jobs iguais aos monitoramentos ativos da tabela (D108 item 5)."""
        desejados = {m.id: m for m in listar_monitoramentos(self.conn, estado="ativo")}
        r = Reconciliacao()
        for mon_id in sorted(set(self._assinaturas) - set(desejados)):
            self._remove(mon_id)
            r.removidos.append(mon_id)
        for mon_id, mon in sorted(desejados.items()):
            assinatura = Assinatura.de(mon)
            atual = self._assinaturas.get(mon_id)
            if atual == assinatura:
                continue
            if atual is not None:
                self._remove(mon_id)
                r.trocados.append(mon_id)
            else:
                r.criados.append(mon_id)
            self._adiciona(mon_id, assinatura)
        return r

    def _remove(self, mon_id: int) -> None:
        self._assinaturas.pop(mon_id, None)
        try:
            self.escalonador.remove_job(job_id(mon_id))
        except LookupError:  # JobLookupError é um KeyError
            pass

    def _adiciona(self, mon_id: int, assinatura: Assinatura) -> None:
        opcoes: dict[str, Any] = dict(JOB_DEFAULTS)
        atrasado = self._disparo_atrasado(mon_id, assinatura)
        if atrasado is not None:
            opcoes["next_run_time"] = atrasado
        self.escalonador.add_job(
            self.disparar,
            assinatura.gatilho(),
            args=(mon_id,),
            id=job_id(mon_id),
            replace_existing=True,
            **opcoes,
        )
        self._assinaturas[mon_id] = assinatura

    def _disparo_atrasado(self, mon_id: int, assinatura: Assinatura) -> datetime | None:
        """O último disparo previsto, se ficou sem verificação e está na tolerância (item 2)."""
        agora = self.agora()
        previsto = assinatura.ultimo_disparo_previsto(agora)
        if previsto is None or (agora - previsto).total_seconds() > MISFIRE_GRACE_S:
            return None
        ultima = self.conn.execute(
            "SELECT MAX(iniciada_em) FROM verificacao WHERE monitoramento_id = ?", (mon_id,)
        ).fetchone()[0]
        if ultima is not None and _de_iso(ultima) >= previsto:
            return None
        return previsto

    async def _job_reconciliar(self) -> None:
        r = self.reconciliar()
        if r.criados or r.trocados or r.removidos:
            log.info(
                "reconciliação: criados %s, trocados %s, removidos %s",
                r.criados,
                r.trocados,
                r.removidos,
            )

    # ------------------------------------------------------------ execução

    async def disparar(self, monitoramento_id: int) -> ResumoVerificacao | None:
        """Função do job (D108 item 3). Devolve o resumo, ou nada se não rodou."""
        mon = obter_monitoramento(self.conn, monitoramento_id)
        if mon is None or mon.estado != "ativo":
            return None  # pausado, arquivado ou excluído: não roda e não grava
        if monitoramento_id in self._em_execucao:
            log.info("monitoramento %d já está rodando: disparo ignorado", monitoramento_id)
            return None
        try:
            return await self._roda(monitoramento_id, origem="agendada")
        except SemFonteAtivaError as exc:
            log.info("monitoramento %d sem fonte ativa: %s", monitoramento_id, exc)
        except Exception:
            # A verificação já foi fechada como `falha` com a causa (D105 item 4).
            log.exception("monitoramento %d falhou", monitoramento_id)
        return None

    async def executar_manual(self, monitoramento_id: int) -> ResumoVerificacao:
        """Execução pedida pela pessoa (``origem='manual'``); vale também para pausado.

        Recusa com ``MonitoramentoArquivadoError`` se o monitoramento está arquivado (D110
        item 4) e com ``MonitoramentoEmExecucaoError`` se ele já está rodando (D107 item 3).
        Outras exceções sobem para quem chamou.
        """
        self._confere_manual(monitoramento_id)
        return await self._roda(monitoramento_id, origem="manual")

    def iniciar_manual(self, monitoramento_id: int) -> asyncio.Task[ResumoVerificacao | None]:
        """Execução manual em segundo plano no mesmo laço (D111 item 3).

        As recusas de ``executar_manual`` acontecem aqui, antes de devolver; a marca de "em
        execução" é posta já, sem ``await`` no meio, e um segundo pedido logo em seguida é
        recusado. Erros da execução ficam no log (a verificação já foi fechada como ``falha``,
        D105 item 4). Precisa de um laço em execução.
        """
        self._confere_manual(monitoramento_id)
        self._em_execucao.add(monitoramento_id)
        tarefa = asyncio.get_running_loop().create_task(
            self._manual_em_segundo_plano(monitoramento_id)
        )
        self._tarefas.add(tarefa)
        tarefa.add_done_callback(self._tarefas.discard)
        return tarefa

    async def _manual_em_segundo_plano(self, monitoramento_id: int) -> ResumoVerificacao | None:
        try:
            return await self._roda(monitoramento_id, origem="manual", ja_marcado=True)
        except SemFonteAtivaError as exc:
            log.info("monitoramento %d sem fonte ativa: %s", monitoramento_id, exc)
        except Exception:
            log.exception("execução manual do monitoramento %d falhou", monitoramento_id)
        return None

    def _confere_manual(self, monitoramento_id: int) -> None:
        mon = obter_monitoramento(self.conn, monitoramento_id)
        if mon is not None and mon.estado == "arquivado":
            raise MonitoramentoArquivadoError(f"monitoramento {monitoramento_id} está arquivado")
        if monitoramento_id in self._em_execucao:
            raise MonitoramentoEmExecucaoError(
                f"monitoramento {monitoramento_id} já está em execução"
            )

    async def aguardar_manuais(self) -> None:
        """Espera as execuções manuais em segundo plano terminarem."""
        await asyncio.gather(*list(self._tarefas), return_exceptions=True)

    async def encerrar_manuais(self) -> None:
        """Cancela as execuções manuais em andamento (encerramento do processo, D110 item 5)."""
        tarefas = list(self._tarefas)
        for t in tarefas:
            t.cancel()
        await asyncio.gather(*tarefas, return_exceptions=True)

    def em_execucao(self, monitoramento_id: int) -> bool:
        return monitoramento_id in self._em_execucao

    async def busca_avulsa(
        self, vertical_slug: str, parametros: Mapping[str, Any], fontes: Sequence[str] = ()
    ) -> list[ResultadoFonte]:
        """Busca avulsa no laço do agendador, com o ``HealthStore`` compartilhado (D111 item 4).

        Não grava ofertas nem verificação; as exceções sobem para quem chamou.
        """
        return await self._buscar(
            self.conn, vertical_slug, parametros, fontes=fontes, store=self.store, **self._opcoes
        )

    async def _roda(
        self, monitoramento_id: int, *, origem: str, ja_marcado: bool = False
    ) -> ResumoVerificacao:
        # Checar e marcar sem `await` no meio: atômico dentro do laço (D107 item 1).
        if not ja_marcado:
            self._em_execucao.add(monitoramento_id)
        try:
            resumo = await self._executar(
                self.conn,
                monitoramento_id,
                origem=origem,
                agora=self.agora(),
                store=self.store,
                **self._opcoes,
            )
        finally:
            self._em_execucao.discard(monitoramento_id)
        if self.notificador is not None:
            # D124 item 2: uma notificação por execução; `apos_execucao` não levanta.
            await self.notificador.apos_execucao(monitoramento_id)
        return resumo

    # ------------------------------------------------------------ retenção

    def reter(self) -> ResultadoRetencao:
        """Retenção (D103 item 4) e manutenção do arquivo do banco (D108 item 6)."""
        r = aplicar_retencao(self.conn, agora=self.agora())
        self.conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchall()
        self.conn.execute("PRAGMA optimize").fetchall()
        log.info(
            "retenção: %d anúncio(s), %d evento(s), %d requisição(ões)",
            r.anuncios,
            r.eventos,
            r.requisicoes,
        )
        return r

    async def _job_retencao(self) -> None:
        self.reter()


# ---------------------------------------------------------------------------------- processo


def criar_escalonador() -> Any:
    """``AsyncIOScheduler`` em UTC com as opções da D108 (jobs em memória)."""
    return AsyncIOScheduler(timezone=UTC, job_defaults=dict(JOB_DEFAULTS))


class BancoNaoMigradoError(RuntimeError):
    """O banco não está na última migração: rode ``scraper-platform migrar``."""


def confere_banco_migrado(conn: sqlite3.Connection) -> None:
    esperada = len(listar_migracoes())
    atual = versao_atual(conn)
    if atual != esperada:
        raise BancoNaoMigradoError(
            f"o banco está na migração {atual:04d} e o código espera {esperada:04d}:"
            " rode `scraper-platform migrar`"
        )


async def rodar_agendador(config: Config, *, parar: asyncio.Event | None = None) -> None:
    """Sobe o processo agendador e roda até ``parar`` (ou até o processo ser interrompido)."""
    conn = abrir(config.db_path)
    try:
        confere_banco_migrado(conn)
        notificador = Notificador.da_config(conn, config)
        escalonador = criar_escalonador()
        agendador = Agendador(
            conn,
            escalonador,
            store=SqliteHealthStore(conn, ao_abrir_disjuntor=notificador.fonte_bloqueada),
            notificador=notificador,
        )
        r = agendador.iniciar()
        log.info("agendador no ar: %d monitoramento(s) agendado(s)", len(r.criados))
        escalonador.start()
        try:
            await (parar or asyncio.Event()).wait()
        finally:
            escalonador.shutdown(wait=False)
            await notificador.aguardar()
    finally:
        conn.close()
