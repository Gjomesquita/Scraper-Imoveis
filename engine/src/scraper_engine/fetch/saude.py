"""Saúde da fonte e do domínio: espaçamento (``Pacer``), disjuntor e o ``HealthStore``.

O estado mora num ``HealthStore``. Na S5a só existe o ``MemoriaHealthStore``, por processo
(D70); a plataforma (S7, D106) implementa a mesma interface sobre SQLite. As regras de cálculo
(``Pacer`` e ``Disjuntor``) operam sobre os estados e chamam ``salva_*`` depois de mudar.
"""

from __future__ import annotations

import asyncio
import random
from collections import deque
from dataclasses import dataclass, field
from typing import Literal, Protocol

from scraper_engine.fetch.classificacao import Kind
from scraper_engine.fetch.relogio import Relogio
from scraper_engine.result import ESTADO_SAUDE, Requisicao
from scraper_engine.spec.models import BreakerSpec, RateLimitSpec

EstadoDoDisjuntor = Literal["fechado", "aberto", "meio_aberto"]

#: Janela do orçamento por hora (S2, 4.4).
JANELA_HORA_S = 3600.0


@dataclass
class EstadoDisjuntor:
    """Estado do disjuntor de uma fonte (nomes de ``fonte_saude``, D69)."""

    estado: EstadoDoDisjuntor = "fechado"
    falhas: dict[str, int] = field(default_factory=dict)
    aberturas: int = 0
    aberto_ate: float | None = None
    sondando: bool = False


@dataclass
class EstadoPacer:
    """Estado do espaçamento de um domínio."""

    multiplicador: float = 1.0
    proxima_em: float = 0.0
    sucessos_seguidos: int = 0
    #: ``Crawl-delay`` do robots.txt, piso do atraso (D71); nulo se ausente.
    piso_s: float | None = None


@dataclass(frozen=True)
class RobotsEmCache:
    """robots.txt lido de uma origem: linhas (nulo = liberar tudo) e quando foi lido."""

    linhas: tuple[str, ...] | None
    lido_em: float


class HealthStore(Protocol):
    """Onde o estado de saúde fica guardado (interface do S2, 5.2; D106).

    Instantes são epoch UTC em segundos (``float``), como no ``Relogio``. ``estado_saude`` é
    o valor que sai em ``estado_saude`` nas estatísticas da run (D75, D106 item 5).
    """

    @property
    def estado_saude(self) -> str: ...
    def disjuntor(self, fonte: str) -> EstadoDisjuntor: ...
    def salva_disjuntor(self, fonte: str, estado: EstadoDisjuntor) -> None: ...
    def pacer(self, dominio: str) -> EstadoPacer: ...
    def salva_pacer(self, dominio: str, estado: EstadoPacer) -> None: ...
    def trava(self, dominio: str) -> asyncio.Lock: ...
    def registra_requisicao(self, fonte: str, dominio: str, em: float) -> None: ...
    def conclui_requisicao(self, fonte: str, requisicao: Requisicao) -> None: ...
    def requisicoes_desde(self, dominio: str, desde: float) -> int: ...
    def robots(self, origem: str) -> RobotsEmCache | None: ...
    def salva_robots(self, origem: str, robots: RobotsEmCache) -> None: ...


class MemoriaHealthStore:
    """``HealthStore`` em memória do processo (D70): nada sobrevive ao fim do processo.

    O orçamento por hora conta por domínio; a fonte recebida em ``registra_requisicao`` não é
    guardada aqui (a plataforma a usa para ``requisicao_log``, D106).
    """

    estado_saude = ESTADO_SAUDE

    def __init__(self) -> None:
        self._disjuntores: dict[str, EstadoDisjuntor] = {}
        self._pacers: dict[str, EstadoPacer] = {}
        self._travas: dict[str, asyncio.Lock] = {}
        self._requisicoes: dict[str, deque[float]] = {}
        self._robots: dict[str, RobotsEmCache] = {}

    def disjuntor(self, fonte: str) -> EstadoDisjuntor:
        return self._disjuntores.setdefault(fonte, EstadoDisjuntor())

    def salva_disjuntor(self, fonte: str, estado: EstadoDisjuntor) -> None:
        self._disjuntores[fonte] = estado

    def pacer(self, dominio: str) -> EstadoPacer:
        return self._pacers.setdefault(dominio, EstadoPacer())

    def salva_pacer(self, dominio: str, estado: EstadoPacer) -> None:
        self._pacers[dominio] = estado

    def trava(self, dominio: str) -> asyncio.Lock:
        return self._travas.setdefault(dominio, asyncio.Lock())

    def registra_requisicao(self, fonte: str, dominio: str, em: float) -> None:
        self._requisicoes.setdefault(dominio, deque()).append(em)

    def conclui_requisicao(self, fonte: str, requisicao: Requisicao) -> None:
        """Nada a guardar em memória; a plataforma grava ``requisicao_log`` aqui (D109)."""

    def requisicoes_desde(self, dominio: str, desde: float) -> int:
        fila = self._requisicoes.get(dominio)
        if not fila:
            return 0
        while fila and fila[0] < desde:
            fila.popleft()
        return len(fila)

    def robots(self, origem: str) -> RobotsEmCache | None:
        return self._robots.get(origem)

    def salva_robots(self, origem: str, robots: RobotsEmCache) -> None:
        self._robots[origem] = robots


class Pacer:
    """Espaçamento de um domínio (S2, 4.1): atraso mínimo + jitter, vezes o multiplicador."""

    def __init__(
        self,
        dominio: str,
        cfg: RateLimitSpec,
        store: HealthStore,
        relogio: Relogio,
        rng: random.Random,
    ) -> None:
        self.dominio = dominio
        self.cfg = cfg
        self.store = store
        self.relogio = relogio
        self.rng = rng

    @property
    def estado(self) -> EstadoPacer:
        return self.store.pacer(self.dominio)

    def base_s(self) -> float:
        """Atraso mínimo efetivo: o da spec, com o ``Crawl-delay`` como piso (D71)."""
        piso = self.estado.piso_s or 0.0
        return max(self.cfg.min_delay_s, piso)

    def teto_s(self) -> float:
        """Maior atraso que o espaçamento normal produz (``max_delay_s`` ou o piso)."""
        return max(self.cfg.max_delay_s, self.base_s())

    def espera_s(self) -> float:
        """Quanto falta para o domínio aceitar a próxima requisição (>= 0)."""
        return max(0.0, self.estado.proxima_em - self.relogio.agora())

    def define_piso(self, piso_s: float | None) -> None:
        estado = self.estado
        estado.piso_s = piso_s
        self.store.salva_pacer(self.dominio, estado)

    def reporta(self, kind: Kind, duracao_s: float, nao_antes_s: float = 0.0) -> None:
        """Atualiza o multiplicador e a próxima vez permitida depois de uma resposta."""
        c, e = self.cfg, self.estado
        if kind in (Kind.RATE_LIMITED, Kind.BLOCKED, Kind.UNEXPECTED_REDIRECT):
            e.multiplicador = min(e.multiplicador * c.on_throttle, c.max_multiplier)
            e.sucessos_seguidos = 0
        elif kind is Kind.SERVER_ERROR or duracao_s > c.slow_after_s:
            e.multiplicador = min(e.multiplicador * c.on_slow, c.max_multiplier)
            e.sucessos_seguidos = 0
        elif kind is Kind.OK:
            e.sucessos_seguidos += 1
            if e.sucessos_seguidos >= c.decay_after:
                e.multiplicador = max(1.0, e.multiplicador * c.decay)
        base = self.base_s()
        atraso = min((base + self.rng.uniform(0, c.jitter_s)) * e.multiplicador, self.teto_s())
        e.proxima_em = self.relogio.agora() + max(atraso, nao_antes_s)
        self.store.salva_pacer(self.dominio, e)


class Disjuntor:
    """Disjuntor de uma fonte (S2, 5.1): fechado, aberto e meio aberto com uma sonda."""

    def __init__(self, fonte: str, cfg: BreakerSpec, store: HealthStore, relogio: Relogio) -> None:
        self.fonte = fonte
        self.cfg = cfg
        self.store = store
        self.relogio = relogio

    @property
    def estado(self) -> EstadoDisjuntor:
        return self.store.disjuntor(self.fonte)

    def permite(self) -> bool:
        """Se uma requisição pode sair agora; passa de aberto a meio aberto no prazo."""
        e = self.estado
        if e.estado == "fechado":
            return True
        if e.estado == "aberto" and self.relogio.agora() >= (e.aberto_ate or 0.0):
            e.estado, e.sondando = "meio_aberto", True
            self.store.salva_disjuntor(self.fonte, e)
            return True
        if e.estado == "meio_aberto" and not e.sondando:
            e.sondando = True
            self.store.salva_disjuntor(self.fonte, e)
            return True
        return False  # aberto, ou meia-abertura com a sonda em andamento

    def _abre(self, e: EstadoDisjuntor, minimo_s: float) -> None:
        duracao = min(self.cfg.open_base_s * 2**e.aberturas, self.cfg.open_cap_s)
        e.estado, e.sondando = "aberto", False
        e.aberto_ate = self.relogio.agora() + max(duracao, minimo_s)
        e.aberturas += 1
        e.falhas.clear()

    def registra(self, kind: Kind, retry_after: float | None = None) -> None:
        """Registra o resultado final de uma requisição (um só por requisição)."""
        e = self.estado
        if kind is Kind.CLIENT_ERROR:
            # Erro de configuração da URL: não conta; libera nova sonda se havia uma.
            e.sondando = False
        elif kind is Kind.OK:
            e.falhas.clear()
            if e.estado != "fechado":
                e.estado, e.aberturas, e.sondando, e.aberto_ate = "fechado", 0, False, None
        elif e.estado == "meio_aberto":
            self._abre(e, retry_after or 0.0)
        else:
            n = e.falhas[kind.value] = e.falhas.get(kind.value, 0) + 1
            if n >= getattr(self.cfg.thresholds, kind.value):
                self._abre(e, retry_after or 0.0)
        self.store.salva_disjuntor(self.fonte, e)
