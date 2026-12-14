"""``Guard``: a fachada por onde passa toda requisição http(s) (S2-1, D35).

Ordem por tentativa: orçamento, disjuntor, vez do domínio (``Pacer``), busca, classificação
(transporte e, se houver, conteúdo via ``validar``), atualização do pacer e do disjuntor,
decisão de retry. ``file://`` nunca passa por aqui (D68).
"""

from __future__ import annotations

import logging
import random
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

from scraper_engine.errors import EngineError
from scraper_engine.fetch.base import ErroDeRede, Fetcher, FetchResult
from scraper_engine.fetch.classificacao import (
    Classificacao,
    Kind,
    classifica,
    host_de,
    hosts_permitidos,
)
from scraper_engine.fetch.relogio import Relogio, RelogioSistema, iso_utc
from scraper_engine.fetch.saude import (
    JANELA_HORA_S,
    Disjuntor,
    HealthStore,
    MemoriaHealthStore,
    Pacer,
    RobotsEmCache,
)
from scraper_engine.result import Requisicao, StopReason
from scraper_engine.spec.models import SourceSpec

log = logging.getLogger("scraper_engine.fetch.guard")

#: Validade do robots.txt em cache (RFC 9309; D71).
VALIDADE_ROBOTS_S = 24 * 3600.0

#: User-agent avaliado no robots.txt (D71).
USER_AGENT_ROBOTS = "*"

Validar = Callable[[FetchResult], Classificacao]
MotivoOrcamento = Literal["run", "hora", "tempo"]


class DisjuntorAberto(EngineError):
    """O disjuntor da fonte não deixa nenhuma requisição sair."""

    def __init__(self, fonte: str, aberto_ate: float | None) -> None:
        ate = iso_utc(aberto_ate) if aberto_ate is not None else "?"
        super().__init__(f"disjuntor da fonte {fonte!r} aberto até {ate}")
        self.aberto_ate = aberto_ate


class OrcamentoEsgotado(EngineError):
    """Orçamento de requisições (por run ou por hora) ou de tempo da run esgotado."""

    def __init__(self, motivo: MotivoOrcamento, mensagem: str) -> None:
        super().__init__(mensagem)
        self.motivo: MotivoOrcamento = motivo


class DominioEmPausa(EngineError):
    """O domínio pediu uma pausa (``Retry-After``) maior do que se espera numa run."""


class RobotsIndisponivel(EngineError):
    """robots.txt em ``strict`` com 5xx, erro de rede ou bloqueio: a run não roda (D71)."""


class RobotsProibe(EngineError):
    """O robots.txt proíbe a URL para o user-agent ``*`` (D71)."""


@dataclass(frozen=True)
class Busca:
    """Resultado de ``Guard.buscar``: última resposta e classificação, tentativas feitas e,
    se a run deve parar depois desta página, o ``stop_reason``."""

    resp: FetchResult | None
    classificacao: Classificacao
    tentativas: int
    parada: StopReason | None = None

    @property
    def ok(self) -> bool:
        return self.classificacao.ok


class Guard:
    """Espaçamento por domínio, disjuntor por fonte, orçamento, retry e robots.txt.

    Um ``Guard`` por run (contagem de requisições da run); o estado entre runs mora no
    ``HealthStore`` (memória do processo por padrão, D70). ``relogio`` e ``rng`` são
    injetáveis para testes sem espera real.
    """

    def __init__(
        self,
        spec: SourceSpec,
        fetcher: Fetcher,
        *,
        store: HealthStore | None = None,
        relogio: Relogio | None = None,
        rng: random.Random | None = None,
    ) -> None:
        self.spec = spec
        self.fetcher = fetcher
        self.store: HealthStore = store if store is not None else MemoriaHealthStore()
        self.relogio: Relogio = relogio if relogio is not None else RelogioSistema()
        self.rng = rng if rng is not None else random.Random()  # noqa: S311 (jitter, não cripto)
        self.hosts = hosts_permitidos(spec)
        self.disjuntor = Disjuntor(spec.source, spec.fetch.breaker, self.store, self.relogio)
        self._pacers: dict[str, Pacer] = {}
        self.requisicoes: list[Requisicao] = []
        self.usadas = 0
        self._inicio = self.relogio.agora()

    # ------------------------------------------------------------ run

    def iniciar_run(self) -> None:
        """Zera a contagem da run (orçamento por run e ``max_run_s``)."""
        self.requisicoes = []
        self.usadas = 0
        self._inicio = self.relogio.agora()

    def pacer(self, dominio: str) -> Pacer:
        if dominio not in self._pacers:
            self._pacers[dominio] = Pacer(
                dominio, self.spec.fetch.rate_limit, self.store, self.relogio, self.rng
            )
        return self._pacers[dominio]

    def aceita(self, url: str) -> bool:
        """Se a URL é http(s) com host permitido pela spec (``hosts_permitidos``)."""
        partes = urlsplit(url)
        if partes.scheme.lower() not in ("http", "https") or not partes.hostname:
            return False
        return not self.hosts or host_de(url) in self.hosts

    async def buscar(self, url: str, validar: Validar | None = None) -> Busca:
        """Busca ``url`` com boas maneiras. Levanta ``DisjuntorAberto``,
        ``OrcamentoEsgotado`` ou ``DominioEmPausa`` se nada pôde ser buscado, e
        ``RobotsIndisponivel``/``RobotsProibe`` em ``robots_policy: strict``."""
        if not self.aceita(url):
            raise ValueError(f"URL fora dos hosts da spec {sorted(self.hosts)}: {url!r}")
        if self.spec.robots_policy == "strict":
            await self._verifica_robots(url)
        return await self._busca(url, validar, verifica_caminho=True)

    # ------------------------------------------------------------ robots.txt

    async def _verifica_robots(self, url: str) -> None:
        partes = urlsplit(url)
        origem = f"{partes.scheme.lower()}://{partes.netloc.lower()}"
        cache = self.store.robots(origem)
        agora = self.relogio.agora()
        if cache is None or agora - cache.lido_em >= VALIDADE_ROBOTS_S:
            busca = await self._busca(f"{origem}/robots.txt", None, verifica_caminho=False)
            if busca.ok and busca.resp is not None:
                linhas: tuple[str, ...] | None = tuple(busca.resp.text.splitlines())
            elif busca.classificacao.kind is Kind.CLIENT_ERROR:
                linhas = None  # D71: outro 4xx libera tudo
            else:
                raise RobotsIndisponivel(
                    f"robots.txt de {origem} indisponível em strict: "
                    f"{busca.classificacao.kind.value} ({busca.classificacao.motivo})"
                )
            cache = RobotsEmCache(linhas, self.relogio.agora())
            self.store.salva_robots(origem, cache)
        pacer = self.pacer(host_de(url))
        if cache.linhas is None:
            pacer.define_piso(None)
            return
        rp = RobotFileParser()
        rp.parse(cache.linhas)
        atraso = rp.crawl_delay(USER_AGENT_ROBOTS)
        pacer.define_piso(float(atraso) if atraso is not None else None)
        if not rp.can_fetch(USER_AGENT_ROBOTS, url):
            raise RobotsProibe(f"robots.txt proíbe a URL: {url}")

    # ------------------------------------------------------------ núcleo

    def _checa_orcamento(self, dominio: str) -> None:
        cfg = self.spec.fetch.rate_limit
        agora = self.relogio.agora()
        if self.usadas >= cfg.max_requests_per_run:
            raise OrcamentoEsgotado(
                "run", f"orçamento da run esgotado: {cfg.max_requests_per_run} requisições"
            )
        if agora - self._inicio >= cfg.max_run_s:
            raise OrcamentoEsgotado("tempo", f"tempo da run esgotado: {cfg.max_run_s:g} s")
        na_hora = self.store.requisicoes_desde(dominio, agora - JANELA_HORA_S)
        if na_hora >= cfg.max_requests_per_hour:
            raise OrcamentoEsgotado(
                "hora",
                f"orçamento por hora do domínio {dominio} esgotado: "
                f"{cfg.max_requests_per_hour} requisições",
            )

    def _teto_espera_s(self, pacer: Pacer) -> float:
        r = self.spec.fetch.retry
        return max(pacer.teto_s(), r.backoff_cap_s, r.max_wait_in_run_s)

    def _libera_sonda(self) -> None:
        e = self.disjuntor.estado
        if e.sondando:
            e.sondando = False
            self.store.salva_disjuntor(self.spec.source, e)

    async def _busca(self, url: str, validar: Validar | None, *, verifica_caminho: bool) -> Busca:
        dominio = host_de(url)
        pacer = self.pacer(dominio)
        retry = self.spec.fetch.retry
        tentativa = 0
        resp: FetchResult | None = None
        ultima = Classificacao(Kind.NETWORK)
        while True:
            try:
                self._checa_orcamento(dominio)
            except OrcamentoEsgotado:
                if tentativa == 0:
                    raise
                return Busca(resp, ultima, tentativa, parada="budget")
            if not self.disjuntor.permite():
                if tentativa == 0:
                    raise DisjuntorAberto(self.spec.source, self.disjuntor.estado.aberto_ate)
                return Busca(resp, ultima, tentativa, parada="breaker")
            if pacer.espera_s() > self._teto_espera_s(pacer):
                self._libera_sonda()
                ate = iso_utc(pacer.estado.proxima_em)
                if tentativa == 0:
                    raise DominioEmPausa(f"domínio {dominio} em pausa até {ate}")
                return Busca(resp, ultima, tentativa, parada="error")
            async with self.store.trava(dominio):
                espera = pacer.espera_s()
                if espera > 0:
                    await self.relogio.dormir(espera)
                tentativa += 1
                self.usadas += 1
                inicio = self.relogio.agora()
                self.store.registra_requisicao(self.spec.source, dominio, inicio)
                multiplicador = pacer.estado.multiplicador
                try:
                    resp = await self.fetcher.fetch(url)
                except ErroDeRede as exc:
                    resp = None
                    ultima = Classificacao(Kind.NETWORK, motivo=f"rede: {exc}")
                    duracao = self.relogio.agora() - inicio
                else:
                    duracao = (
                        resp.duracao_s
                        if resp.duracao_s is not None
                        else self.relogio.agora() - inicio
                    )
                    ultima = classifica(
                        resp,
                        self.spec.fetch.guards,
                        self.relogio.agora(),
                        hosts=self.hosts,
                        verifica_caminho=verifica_caminho,
                    )
                    if ultima.ok and validar is not None:
                        ultima = validar(resp)
                backoff = 0.0
                if not ultima.ok:
                    teto = min(retry.backoff_cap_s, retry.backoff_base_s * 2 ** (tentativa - 1))
                    backoff = self.rng.uniform(0, teto)
                pacer.reporta(ultima.kind, duracao, max(ultima.retry_after or 0.0, backoff))
                requisicao = Requisicao(
                    url=url,
                    em=inicio,
                    status_http=resp.status if resp is not None else None,
                    tipo=ultima.kind.value,
                    duracao_ms=max(0, round(duracao * 1000)),
                    bytes=len(resp.body) if resp is not None else None,
                    tentativa=tentativa,
                    espera_s=round(espera, 3),
                    multiplicador=multiplicador,
                )
                self.requisicoes.append(requisicao)
                self.store.conclui_requisicao(self.spec.source, requisicao)
            self.disjuntor.registra(ultima.kind, ultima.retry_after)
            if ultima.ok:
                return Busca(resp, ultima, tentativa)
            log.warning(
                "requisição %s (tentativa %d): %s (%s)",
                url,
                tentativa,
                ultima.kind.value,
                ultima.motivo,
            )
            if (ultima.retry_after or 0.0) > retry.max_wait_in_run_s:
                return Busca(resp, ultima, tentativa, parada="error")
            if tentativa > getattr(retry.retries, ultima.kind.value, 0):
                return Busca(resp, ultima, tentativa)

    # ------------------------------------------------------------ estatísticas

    def instantaneo(self) -> tuple[dict[str, Any], dict[str, float], dict[str, Any]]:
        """(disjuntor, espaçamento por domínio, orçamento) para as estatísticas (D69)."""
        e = self.disjuntor.estado
        disjuntor: dict[str, Any] = {
            "estado": e.estado,
            "falhas": dict(e.falhas),
            "aberturas": e.aberturas,
            "aberto_ate": iso_utc(e.aberto_ate) if e.aberto_ate is not None else None,
        }
        espacamento = {d: p.estado.multiplicador for d, p in self._pacers.items()}
        cfg = self.spec.fetch.rate_limit
        agora = self.relogio.agora()
        orcamento: dict[str, Any] = {
            "requisicoes_run": self.usadas,
            "max_requests_per_run": cfg.max_requests_per_run,
            "requisicoes_hora": {
                d: self.store.requisicoes_desde(d, agora - JANELA_HORA_S) for d in self._pacers
            },
            "max_requests_per_hour": cfg.max_requests_per_hour,
        }
        return disjuntor, espacamento, orcamento
