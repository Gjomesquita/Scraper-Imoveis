"""S5a: classificação (``Kind``), ``Retry-After``, ``Guard`` (retry, espaçamento, disjuntor,
orçamento) e robots.txt (D71). Sem rede: relógio falso e fetcher roteirizado."""

from __future__ import annotations

import random
from collections.abc import Callable
from datetime import UTC, datetime
from email.utils import format_datetime
from typing import Any

import pytest
from scraper_engine.fetch.base import ErroDeRede, FetchResult
from scraper_engine.fetch.classificacao import (
    LIMITE_MARCADORES,
    Classificacao,
    Kind,
    classifica,
    hosts_permitidos,
    parse_retry_after,
)
from scraper_engine.fetch.guard import (
    DisjuntorAberto,
    DominioEmPausa,
    Guard,
    OrcamentoEsgotado,
    RobotsIndisponivel,
    RobotsProibe,
)
from scraper_engine.fetch.saude import MemoriaHealthStore
from scraper_engine.spec import parse_spec
from scraper_engine.spec.models import GuardsSpec, SourceSpec

T0 = 1_800_000_000.0
BASE = "https://site.example"
P1, P2, P3 = f"{BASE}/lista?p=1", f"{BASE}/lista?p=2", f"{BASE}/lista?p=3"
ROBOTS = f"{BASE}/robots.txt"


class RelogioFalso:
    """``dormir`` só avança o tempo (S2, 9.1)."""

    def __init__(self, t: float = T0) -> None:
        self.t = t
        self.dormidas: list[float] = []

    def agora(self) -> float:
        return self.t

    async def dormir(self, segundos: float) -> None:
        self.dormidas.append(segundos)
        self.t += max(0.0, segundos)


Passo = FetchResult | Exception | Callable[[str], FetchResult]


class Roteiro:
    """Fetcher roteirizado: cada URL devolve os passos em ordem (o último se repete)."""

    def __init__(self, relogio: RelogioFalso, passos: dict[str, list[Passo]]) -> None:
        self.relogio = relogio
        self.passos = {u: list(p) for u, p in passos.items()}
        self.chamadas: list[tuple[str, float]] = []

    def urls(self) -> list[str]:
        return [u for u, _ in self.chamadas]

    async def fetch(self, url: str) -> FetchResult:
        self.chamadas.append((url, self.relogio.agora()))
        fila = self.passos.get(url)
        if not fila:
            return resp(url, 404)
        passo = fila.pop(0) if len(fila) > 1 else fila[0]
        if isinstance(passo, Exception):
            raise passo
        if callable(passo):
            return passo(url)
        return passo


def resp(
    url: str,
    status: int = 200,
    corpo: bytes = b"ok",
    headers: dict[str, str] | None = None,
    url_final: str | None = None,
    duracao_s: float | None = 0.5,
) -> FetchResult:
    return FetchResult(
        url=url,
        status=status,
        body=corpo,
        headers=headers or {},
        url_final=url_final or url,
        duracao_s=duracao_s,
    )


def spec(fetch: dict[str, Any] | None = None, robots: str = "ignore") -> SourceSpec:
    dados: dict[str, Any] = {
        "source": "fonte-teste",
        "vertical": "v",
        "base_url": f"{BASE}/lista",
        "robots_policy": robots,
        "extract": {"type": "rsc_json", "items_key": "items"},
        "fields": {"id": {"path": "id"}},
    }
    if fetch is not None:
        dados["fetch"] = fetch
    return parse_spec(dados)


def guard(
    passos: dict[str, list[Passo]],
    *,
    fetch: dict[str, Any] | None = None,
    robots: str = "ignore",
    store: MemoriaHealthStore | None = None,
    relogio: RelogioFalso | None = None,
) -> tuple[Guard, Roteiro, RelogioFalso]:
    rel = relogio or RelogioFalso()
    rot = Roteiro(rel, passos)
    g = Guard(spec(fetch, robots), rot, store=store, relogio=rel, rng=random.Random(1))  # noqa: S311
    return g, rot, rel


def intervalos(rot: Roteiro) -> list[float]:
    tempos = [t for _, t in rot.chamadas]
    return [b - a for a, b in zip(tempos, tempos[1:], strict=False)]


# ---------------------------------------------------------------- classificação (S2, seção 3)

GUARDS = GuardsSpec(
    block_markers=["Attention Required", "you have been blocked"],
    allowed_hosts=["site.example"],
    allowed_path_prefixes=["/lista"],
    min_bytes=10,
)
HOSTS = frozenset({"site.example"})
GRANDE = b"x" * 100


@pytest.mark.parametrize(
    ("r", "kind"),
    [
        (resp(P1, 200, GRANDE), Kind.OK),
        (resp(P1, 200, b"<h1>Attention Required!</h1>" + GRANDE), Kind.BLOCKED),
        (resp(P1, 403, b"x"), Kind.BLOCKED),
        (resp(P1, 429, b""), Kind.RATE_LIMITED),
        (resp(P1, 500, b""), Kind.SERVER_ERROR),
        (resp(P1, 503, b""), Kind.SERVER_ERROR),
        (resp(P1, 404, b""), Kind.CLIENT_ERROR),
        (resp(P1, 410, b""), Kind.CLIENT_ERROR),
        (resp(P1, 301, b""), Kind.UNEXPECTED_REDIRECT),
        (resp(P1, 200, GRANDE, url_final="https://login.example/entrar"), Kind.UNEXPECTED_REDIRECT),
        (resp(P1, 200, GRANDE, url_final=f"{BASE}/captcha"), Kind.UNEXPECTED_REDIRECT),
        (resp(P1, 200, GRANDE, url_final=f"{BASE}/lista/outra"), Kind.OK),
        (resp(P1, 200, b"curto"), Kind.PAYLOAD_MISSING),
    ],
)
def test_classifica_cada_kind(r: FetchResult, kind: Kind) -> None:
    assert classifica(r, GUARDS, T0, hosts=HOSTS).kind is kind


def test_marcador_vale_mesmo_com_200_e_antes_do_status() -> None:
    r = resp(P1, 429, b"You Have Been Blocked")
    assert classifica(r, GUARDS, T0, hosts=HOSTS).kind is Kind.BLOCKED


def test_marcador_so_nos_primeiros_200_kb() -> None:
    corpo = b"a" * LIMITE_MARCADORES + b"Attention Required"
    assert classifica(resp(P1, 200, corpo), GUARDS, T0, hosts=HOSTS).kind is Kind.OK


def test_sem_transporte_pula_hosts_caminho_e_min_bytes() -> None:
    """D68: ``file://`` só passa pela classificação de conteúdo."""
    r = resp("file:///x.html", 200, b"y", url_final="file:///x.html")
    assert classifica(r, GUARDS, T0, hosts=HOSTS, transporte=False).ok
    marcado = resp("file:///x.html", 200, b"Attention Required")
    assert classifica(marcado, GUARDS, T0, transporte=False).kind is Kind.BLOCKED


def test_retry_after_vem_na_classificacao() -> None:
    r = resp(P1, 429, b"", headers={"retry-after": "30"})
    assert classifica(r, GUARDS, T0) == Classificacao(Kind.RATE_LIMITED, 30.0, "HTTP 429")


def test_hosts_permitidos_caem_na_base_url() -> None:
    assert hosts_permitidos(spec()) == {"site.example"}
    com_lista = spec({"guards": {"allowed_hosts": ["A.example", "b.example"]}})
    assert hosts_permitidos(com_lista) == {"a.example", "b.example"}


def test_parse_retry_after() -> None:
    futuro = format_datetime(datetime.fromtimestamp(T0 + 90, UTC), usegmt=True)
    passado = format_datetime(datetime.fromtimestamp(T0 - 90, UTC), usegmt=True)
    assert parse_retry_after("30", T0) == 30.0
    assert parse_retry_after(" 7 ", T0) == 7.0
    assert parse_retry_after(futuro, T0) == pytest.approx(90.0)
    assert parse_retry_after(passado, T0) == 0.0
    assert parse_retry_after("lixo", T0) is None
    assert parse_retry_after("-5", T0) is None
    assert parse_retry_after(None, T0) is None
    assert parse_retry_after("", T0) is None
    assert parse_retry_after("999999", T0) == 21600.0  # teto de 6 h


# ---------------------------------------------------------------- retry (S2, seção 3 e 4.3)


async def test_403_nunca_e_retentado() -> None:
    g, rot, _ = guard({P1: [resp(P1, 403)]})
    busca = await g.buscar(P1)
    assert (busca.ok, busca.classificacao.kind, busca.tentativas) == (False, Kind.BLOCKED, 1)
    assert rot.urls() == [P1]


async def test_pagina_de_bloqueio_com_200_nunca_e_retentada() -> None:
    g, rot, _ = guard(
        {P1: [resp(P1, 200, b"Attention Required")]},
        fetch={"guards": {"block_markers": ["attention required"]}},
    )
    busca = await g.buscar(P1)
    assert busca.classificacao.kind is Kind.BLOCKED
    assert len(rot.chamadas) == 1


@pytest.mark.parametrize("status", [404, 400, 301])
async def test_client_error_e_redirect_nao_sao_retentados(status: int) -> None:
    g, rot, _ = guard({P1: [resp(P1, status)]})
    assert (await g.buscar(P1)).tentativas == 1
    assert len(rot.chamadas) == 1


async def test_rede_depois_503_depois_200() -> None:
    g, rot, _ = guard({P1: [ErroDeRede("timeout"), resp(P1, 503), resp(P1, 200)]})
    busca = await g.buscar(P1)
    assert (busca.ok, busca.tentativas) == (True, 3)
    assert [r.tipo for r in g.requisicoes] == ["network", "server_error", "ok"]
    assert [r.status_http for r in g.requisicoes] == [None, 503, 200]
    assert [r.tentativa for r in g.requisicoes] == [1, 2, 3]
    assert g.requisicoes[0].bytes is None


@pytest.mark.parametrize(
    ("passo", "chamadas"),
    [
        (ErroDeRede("dns"), 3),  # network: 2 retries
        (resp(P1, 500), 3),  # server_error: 2 retries
        (resp(P1, 429), 3),  # rate_limited sem Retry-After: 2 retries
    ],
)
async def test_retries_por_tipo(passo: Passo, chamadas: int) -> None:
    g, rot, _ = guard({P1: [passo]})
    busca = await g.buscar(P1)
    assert not busca.ok
    assert len(rot.chamadas) == chamadas


async def test_retries_configuraveis_na_spec() -> None:
    g, rot, _ = guard({P1: [ErroDeRede("x")]}, fetch={"retry": {"retries": {"network": 0}}})
    await g.buscar(P1)
    assert len(rot.chamadas) == 1


async def test_payload_missing_via_validar_retenta_uma_vez() -> None:
    g, rot, _ = guard({P1: [resp(P1)]})
    busca = await g.buscar(P1, lambda r: Classificacao(Kind.PAYLOAD_MISSING, motivo="sem array"))
    assert (busca.classificacao.kind, busca.tentativas) == (Kind.PAYLOAD_MISSING, 2)


async def test_layout_broken_via_validar_nao_retenta() -> None:
    g, rot, _ = guard({P1: [resp(P1)]})
    busca = await g.buscar(P1, lambda r: Classificacao(Kind.LAYOUT_BROKEN))
    assert (busca.classificacao.kind, busca.tentativas) == (Kind.LAYOUT_BROKEN, 1)


async def test_backoff_jitter_total_dentro_do_teto() -> None:
    g, rot, _ = guard({P1: [ErroDeRede("x")]}, fetch={"rate_limit": {"jitter_s": 0}})
    await g.buscar(P1)
    # espera = max(atraso do pacer (7 s), backoff U(0, 5) e U(0, 10)): nunca soma
    assert all(7.0 <= i <= 10.0 for i in intervalos(rot))


# ---------------------------------------------------------------- Retry-After (S2, 4.2)


async def test_429_com_retry_after_curto_espera_e_tenta_de_novo() -> None:
    g, rot, _ = guard({P1: [resp(P1, 429, headers={"Retry-After": "30"}), resp(P1)]})
    busca = await g.buscar(P1)
    assert (busca.ok, busca.tentativas) == (True, 2)
    assert intervalos(rot)[0] >= 30
    assert g.requisicoes[1].espera_s >= 30
    assert g.requisicoes[1].multiplicador == 2.0  # x on_throttle depois do 429


async def test_429_com_retry_after_longo_nao_espera_e_para_a_run() -> None:
    g, rot, rel = guard({P1: [resp(P1, 429, headers={"Retry-After": "3600"})], P2: [resp(P2)]})
    busca = await g.buscar(P1)
    assert (busca.ok, busca.tentativas, busca.parada) == (False, 1, "error")
    assert len(rot.chamadas) == 1
    assert g.pacer("site.example").estado.proxima_em >= rel.agora() + 3600
    with pytest.raises(DominioEmPausa):
        await g.buscar(P2)
    assert len(rot.chamadas) == 1


async def test_503_com_retry_after_curto_respeita_a_espera() -> None:
    g, rot, _ = guard({P1: [resp(P1, 503, headers={"retry-after": "60"}), resp(P1)]})
    assert (await g.buscar(P1)).ok
    assert intervalos(rot)[0] >= 60


# ---------------------------------------------------------------- espaçamento (S2, 4.1)


async def test_espacamento_entre_7_e_11_s() -> None:
    g, rot, rel = guard({P1: [resp(P1)], P2: [resp(P2)], P3: [resp(P3)]})
    for url in (P1, P2, P3, P1):
        assert (await g.buscar(url)).ok
    assert rot.chamadas[0][1] == T0  # a primeira não espera
    assert all(7.0 <= i <= 11.0 for i in intervalos(rot))
    assert g.requisicoes[0].espera_s == 0.0
    assert all(7.0 <= r.espera_s <= 11.0 for r in g.requisicoes[1:])


async def test_multiplicador_dobra_no_429_e_decai_com_sucessos() -> None:
    g, _, _ = guard(
        {P1: [resp(P1, 429), resp(P1)]}, fetch={"retry": {"retries": {"rate_limited": 0}}}
    )
    pacer = g.pacer("site.example")
    await g.buscar(P1)
    assert pacer.estado.multiplicador == 2.0
    vistos = []
    for _ in range(5):
        await g.buscar(P1)
        vistos.append(round(pacer.estado.multiplicador, 4))
    assert vistos == [2.0, 1.6, 1.28, 1.024, 1.0]


async def test_lentidao_e_5xx_multiplicam_por_1_5() -> None:
    g, _, _ = guard({P1: [resp(P1, duracao_s=9.0)]})
    busca = await g.buscar(P1)
    assert busca.ok  # lentidão não é falha
    assert g.pacer("site.example").estado.multiplicador == 1.5
    g2, _, _ = guard({P1: [resp(P1, 500)]}, fetch={"retry": {"retries": {"server_error": 0}}})
    await g2.buscar(P1)
    assert g2.pacer("site.example").estado.multiplicador == 1.5


async def test_multiplicador_tem_teto() -> None:
    g, _, _ = guard(
        {P1: [resp(P1, 403)]},
        fetch={"breaker": {"thresholds": {"blocked": 50}}, "rate_limit": {"max_multiplier": 4}},
    )
    for _ in range(4):
        await g.buscar(P1)
    assert g.pacer("site.example").estado.multiplicador == 4.0


async def test_espacamento_e_por_dominio_e_compartilhado_entre_runs() -> None:
    store = MemoriaHealthStore()
    rel = RelogioFalso()
    g1, rot1, _ = guard({P1: [resp(P1)]}, store=store, relogio=rel)
    g2, rot2, _ = guard({P2: [resp(P2)]}, store=store, relogio=rel)
    await g1.buscar(P1)
    await g2.buscar(P2)  # outra run, mesmo domínio: espera o que falta
    assert rot2.chamadas[0][1] - rot1.chamadas[0][1] >= 7.0


# ---------------------------------------------------------------- disjuntor (S2, 5.1)


async def test_disjuntor_abre_no_segundo_403_e_nao_busca_mais() -> None:
    g, rot, rel = guard({P1: [resp(P1, 403)]})
    await g.buscar(P1)
    assert g.disjuntor.estado.estado == "fechado"
    assert g.disjuntor.estado.falhas == {"blocked": 1}
    await g.buscar(P1)
    e = g.disjuntor.estado
    assert (e.estado, e.aberturas) == ("aberto", 1)
    assert e.aberto_ate == pytest.approx(rel.agora() + 1800)
    with pytest.raises(DisjuntorAberto):
        await g.buscar(P1)
    assert len(rot.chamadas) == 2


@pytest.mark.parametrize(
    ("passo", "limite"),
    [(resp(P1, 429), 3), (ErroDeRede("x"), 5), (resp(P1, 500), 4), (resp(P1, 302), 2)],
)
async def test_limites_por_tipo(passo: Passo, limite: int) -> None:
    sem_retry = {"network": 0, "rate_limited": 0, "server_error": 0, "payload_missing": 0}
    g, rot, _ = guard({P1: [passo]}, fetch={"retry": {"retries": sem_retry}})
    for _ in range(limite - 1):
        await g.buscar(P1)
    assert g.disjuntor.estado.estado == "fechado"
    await g.buscar(P1)
    assert g.disjuntor.estado.estado == "aberto"


async def test_client_error_nao_conta_e_sucesso_zera() -> None:
    g, _, _ = guard({P1: [resp(P1, 404)], P2: [resp(P2, 403), resp(P2)]})
    for _ in range(5):
        await g.buscar(P1)
    assert g.disjuntor.estado.falhas == {}
    await g.buscar(P2)
    assert g.disjuntor.estado.falhas == {"blocked": 1}
    await g.buscar(P2)
    assert g.disjuntor.estado.falhas == {}


async def test_layout_broken_em_runs_seguidas_abre_o_disjuntor() -> None:
    """O veredito de conteúdo é o único registro da requisição (não é zerado pelo 200)."""
    store, rel = MemoriaHealthStore(), RelogioFalso()
    quebrado = lambda r: Classificacao(Kind.LAYOUT_BROKEN)  # noqa: E731
    for _ in range(2):
        g, _, _ = guard({P1: [resp(P1)]}, store=store, relogio=rel)
        g.iniciar_run()
        await g.buscar(P1, quebrado)
    assert store.disjuntor("fonte-teste").estado == "aberto"


async def test_meia_abertura_sonda_falha_reabre_com_pausa_dobrada_e_sonda_ok_fecha() -> None:
    g, rot, rel = guard({P1: [resp(P1, 403), resp(P1, 403), resp(P1, 403), resp(P1)]})
    await g.buscar(P1)
    await g.buscar(P1)
    e = g.disjuntor.estado
    assert e.estado == "aberto"
    rel.t = (e.aberto_ate or 0) + 1
    g.iniciar_run()  # outra run, horas depois
    busca = await g.buscar(P1)  # sonda: 403 de novo
    assert not busca.ok
    assert (e.estado, e.aberturas) == ("aberto", 2)
    assert (e.aberto_ate or 0) - rel.agora() == pytest.approx(3600)  # 30 min x 2
    rel.t = (e.aberto_ate or 0) + 1
    g.iniciar_run()  # outra run, horas depois
    assert (await g.buscar(P1)).ok  # sonda ok
    assert (e.estado, e.aberturas, e.falhas, e.aberto_ate) == ("fechado", 0, {}, None)
    assert len(rot.chamadas) == 4


async def test_meia_abertura_permite_uma_sonda_so() -> None:
    g, rot, rel = guard({P1: [ErroDeRede("x")]}, fetch={"breaker": {"thresholds": {"network": 1}}})
    await g.buscar(P1)  # abre na 1ª falha; os retries não saem com o disjuntor aberto
    assert len(rot.chamadas) == 1
    rel.t = (g.disjuntor.estado.aberto_ate or 0) + 1
    g.iniciar_run()
    busca = await g.buscar(P1)  # sonda falha e reabre; o retry não sai
    assert (busca.tentativas, busca.parada) == (1, "breaker")
    assert len(rot.chamadas) == 2


async def test_pausa_do_disjuntor_tem_teto_e_piso_do_retry_after() -> None:
    g, _, rel = guard(
        {P1: [resp(P1, 429, headers={"Retry-After": "5000"})]},
        fetch={"breaker": {"thresholds": {"rate_limited": 1}, "open_cap_s": 3000}},
    )
    await g.buscar(P1)
    assert (g.disjuntor.estado.aberto_ate or 0) - rel.agora() == pytest.approx(5000)


# ---------------------------------------------------------------- orçamento (S2, 4.4; D66)


async def test_orcamento_por_run() -> None:
    g, rot, _ = guard({P1: [resp(P1)]}, fetch={"rate_limit": {"max_requests_per_run": 2}})
    await g.buscar(P1)
    await g.buscar(P1)
    with pytest.raises(OrcamentoEsgotado) as exc:
        await g.buscar(P1)
    assert exc.value.motivo == "run"
    assert len(rot.chamadas) == 2
    g.iniciar_run()
    assert (await g.buscar(P1)).ok


async def test_orcamento_esgotado_no_meio_dos_retries_para_a_run() -> None:
    g, rot, _ = guard({P1: [ErroDeRede("x")]}, fetch={"rate_limit": {"max_requests_per_run": 2}})
    busca = await g.buscar(P1)
    assert (busca.ok, busca.tentativas, busca.parada) == (False, 2, "budget")


async def test_orcamento_por_hora_por_dominio_entre_runs() -> None:
    store, rel = MemoriaHealthStore(), RelogioFalso()
    cfg = {"rate_limit": {"max_requests_per_hour": 2}}
    g1, _, _ = guard({P1: [resp(P1)]}, fetch=cfg, store=store, relogio=rel)
    await g1.buscar(P1)
    await g1.buscar(P1)
    g2, rot2, _ = guard({P1: [resp(P1)]}, fetch=cfg, store=store, relogio=rel)
    with pytest.raises(OrcamentoEsgotado) as exc:
        await g2.buscar(P1)
    assert exc.value.motivo == "hora"
    assert rot2.chamadas == []
    assert store.disjuntor("fonte-teste").falhas == {}  # não conta no disjuntor (D66)
    rel.t += 3600
    g2.iniciar_run()
    assert (await g2.buscar(P1)).ok


async def test_tempo_maximo_da_run() -> None:
    g, rot, rel = guard({P1: [resp(P1)]}, fetch={"rate_limit": {"max_run_s": 100}})
    await g.buscar(P1)
    rel.t += 100
    with pytest.raises(OrcamentoEsgotado) as exc:
        await g.buscar(P1)
    assert exc.value.motivo == "tempo"


# ---------------------------------------------------------------- robots.txt (S2-9, D71)

ROBOTS_TXT = b"User-agent: *\nDisallow: /privado\nCrawl-delay: 20\n"


async def test_strict_busca_robots_uma_vez_respeita_disallow_e_crawl_delay() -> None:
    privado = f"{BASE}/privado/x"
    g, rot, rel = guard(
        {ROBOTS: [resp(ROBOTS, 200, ROBOTS_TXT)], P1: [resp(P1)], P2: [resp(P2)]},
        robots="strict",
    )
    assert (await g.buscar(P1)).ok
    with pytest.raises(RobotsProibe):
        await g.buscar(privado)
    assert (await g.buscar(P2)).ok
    assert rot.urls() == [ROBOTS, P1, P2]
    assert all(i >= 20 for i in intervalos(rot)[1:])  # Crawl-delay vira piso do atraso
    assert g.requisicoes[0].url == ROBOTS  # conta no orçamento e aparece nas requisições
    rel.t += 24 * 3600
    g.iniciar_run()
    await g.buscar(P1)
    assert rot.urls().count(ROBOTS) == 2  # cache de até 24 h


async def test_robots_avalia_user_agent_estrela() -> None:
    txt = b"User-agent: outro-robo\nDisallow: /\n\nUser-agent: *\nAllow: /\n"
    g, _, _ = guard({ROBOTS: [resp(ROBOTS, 200, txt)], P1: [resp(P1)]}, robots="strict")
    assert (await g.buscar(P1)).ok


async def test_robots_ignore_nao_busca() -> None:
    g, rot, _ = guard({ROBOTS: [resp(ROBOTS, 200, b"User-agent: *\nDisallow: /\n")]})
    assert (await g.buscar(P1)).classificacao.kind is Kind.CLIENT_ERROR  # roteiro sem P1: 404
    assert ROBOTS not in rot.urls()


async def test_robots_4xx_libera_tudo() -> None:
    g, rot, _ = guard({ROBOTS: [resp(ROBOTS, 404)], P1: [resp(P1)]}, robots="strict")
    assert (await g.buscar(P1)).ok
    assert rot.urls() == [ROBOTS, P1]


@pytest.mark.parametrize(
    ("passo", "tipo", "tentativas"),
    [
        (resp(ROBOTS, 503), "server_error", 3),
        (ErroDeRede("dns"), "network", 3),
        (resp(ROBOTS, 403), "blocked", 1),
    ],
)
async def test_robots_indisponivel_bloqueia_a_run(passo: Passo, tipo: str, tentativas: int) -> None:
    g, rot, _ = guard({ROBOTS: [passo], P1: [resp(P1)]}, robots="strict")
    with pytest.raises(RobotsIndisponivel, match=tipo):
        await g.buscar(P1)
    assert rot.urls() == [ROBOTS] * tentativas  # nenhuma página buscada
    if tipo == "blocked":
        assert g.disjuntor.estado.falhas == {"blocked": 1}  # 403 entra no disjuntor


async def test_robots_nao_aplica_min_bytes_nem_prefixo_de_caminho() -> None:
    g, _, _ = guard(
        {ROBOTS: [resp(ROBOTS, 200, ROBOTS_TXT)], P1: [resp(P1, 200, b"x" * 50)]},
        robots="strict",
        fetch={"guards": {"min_bytes": 40, "allowed_path_prefixes": ["/lista"]}},
    )
    assert (await g.buscar(P1)).ok


# ---------------------------------------------------------------- outros


async def test_url_fora_dos_hosts_da_spec_e_recusada_sem_buscar() -> None:
    g, rot, _ = guard({})
    with pytest.raises(ValueError, match="fora dos hosts"):
        await g.buscar("https://outro.example/x")
    assert rot.chamadas == []


async def test_instantaneo_usa_os_nomes_da_d69() -> None:
    g, _, _ = guard({P1: [resp(P1, 403)]})
    await g.buscar(P1)
    disjuntor, espacamento, orcamento = g.instantaneo()
    assert disjuntor == {
        "estado": "fechado",
        "falhas": {"blocked": 1},
        "aberturas": 0,
        "aberto_ate": None,
    }
    assert espacamento == {"site.example": 2.0}
    assert orcamento == {
        "requisicoes_run": 1,
        "max_requests_per_run": 12,
        "requisicoes_hora": {"site.example": 1},
        "max_requests_per_hour": 90,
    }
    r = g.requisicoes[0].como_dict()
    assert list(r) == [
        "url",
        "status_http",
        "tipo",
        "duracao_ms",
        "bytes",
        "tentativa",
        "espera_s",
        "multiplicador",
    ]
    assert (r["status_http"], r["tipo"], r["duracao_ms"], r["bytes"]) == (403, "blocked", 500, 2)


def test_kind_tem_os_valores_do_check_da_migracao() -> None:
    assert [k.value for k in Kind] == [
        "ok",
        "network",
        "rate_limited",
        "blocked",
        "server_error",
        "client_error",
        "unexpected_redirect",
        "payload_missing",
        "layout_broken",
    ]
