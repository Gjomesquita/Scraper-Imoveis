"""S5a no pipeline e no CLI: ``Guard`` em URLs http(s), ``file://`` fora dele (D68),
``expect`` (D65), desfechos e ``stop_reason`` (D66, D67), estatísticas (D69, D70) e
``--log-level`` (D72). Sem rede: fetcher roteirizado e relógio falso."""

from __future__ import annotations

import io
import json
import random
import sys
from datetime import UTC, datetime
from importlib.metadata import EntryPoint
from pathlib import Path
from typing import Any

import pytest
import yaml
from scraper_engine import GRUPO_VERTICAIS, Pipeline, VerticalRegistrada, descobrir_vertical
from scraper_engine.cli import main
from scraper_engine.fetch.base import FakeFetcher, FetchResult
from scraper_engine.fetch.guard import Guard
from scraper_engine.fetch.saude import MemoriaHealthStore
from scraper_engine.result import RunResult
from scraper_engine.spec import parse_spec
from scraper_engine.spec.models import SourceSpec

TOY = Path(__file__).parent / "fixtures" / "toy"
SPEC = TOY / "livros.yaml"
ARQ1 = (TOY / "pagina_1.html").as_uri()
BASE = "https://livraria.example"
P1, P2, P3 = f"{BASE}/livros?p=1", f"{BASE}/livros?p=2", f"{BASE}/livros?p=3"
ROBOTS = f"{BASE}/robots.txt"
T0 = 1_800_000_000.0


class RelogioFalso:
    def __init__(self, t: float = T0) -> None:
        self.t = t
        self.dormidas: list[float] = []

    def agora(self) -> float:
        return self.t

    async def dormir(self, segundos: float) -> None:
        self.dormidas.append(segundos)
        self.t += max(0.0, segundos)


class Roteiro:
    """URL -> respostas em ordem (a última se repete); URL desconhecida responde 404."""

    def __init__(self, passos: dict[str, list[FetchResult]]) -> None:
        self.passos = {u: list(p) for u, p in passos.items()}
        self.urls: list[str] = []

    async def fetch(self, url: str) -> FetchResult:
        self.urls.append(url)
        fila = self.passos.get(url)
        if not fila:
            return FetchResult(url=url, status=404, body=b"")
        return fila.pop(0) if len(fila) > 1 else fila[0]


def html_rsc(payload: Any) -> str:
    return f"<script>self.__next_f.push([1,{json.dumps(json.dumps(payload))}])</script>"


def livro(i: int, *, valido: bool = True) -> dict[str, Any]:
    dados: dict[str, Any] = {"title": f"Livro {i}", "price": "R$ 10,00"}
    if valido:
        dados["bookId"] = i
    return dados


def pagina(
    url: str, livros: list[dict[str, Any]], total: int | None = 99, status: int = 200
) -> FetchResult:
    page: dict[str, Any] = {"perPage": 2, "books": livros}
    if total is not None:
        page["totalBooks"] = total
    corpo = html_rsc({"page": page}).encode("utf-8")
    return FetchResult(url=url, status=status, body=corpo, url_final=url, duracao_s=0.2)


def ok(url: str) -> FetchResult:
    return pagina(url, [livro(1), livro(2)])


def bruta(
    url: str, status: int, corpo: bytes = b"", headers: dict[str, str] | None = None
) -> FetchResult:
    return FetchResult(url=url, status=status, body=corpo, headers=headers or {}, url_final=url)


def spec_toy(**mudancas: Any) -> SourceSpec:
    dados = yaml.safe_load(SPEC.read_text(encoding="utf-8"))
    dados["robots_policy"] = "ignore"
    dados.update(mudancas)
    return parse_spec(dados)


def relogio_iso() -> datetime:
    return datetime(2026, 12, 7, 12, 0, 0, tzinfo=UTC)


async def roda(
    urls: list[str],
    passos: dict[str, list[FetchResult]],
    *,
    spec: SourceSpec | None = None,
    store: MemoriaHealthStore | None = None,
    relogio: RelogioFalso | None = None,
) -> tuple[RunResult, Roteiro, RelogioFalso]:
    spec = spec or spec_toy()
    rel = relogio or RelogioFalso()
    rot = Roteiro(passos)
    guard = Guard(spec, rot, store=store, relogio=rel, rng=random.Random(1))  # noqa: S311
    pipeline = Pipeline(spec, FakeFetcher({}), relogio_iso, guard=guard)
    return await pipeline.run(urls), rot, rel


# ---------------------------------------------------------------- file:// (D68)


async def test_file_nao_passa_pelo_guard_nem_por_min_bytes() -> None:
    from scraper_engine.fetch import ArquivoFetcher

    spec = spec_toy(fetch={"guards": {"min_bytes": 10_000_000, "allowed_path_prefixes": ["/x"]}})
    rel = RelogioFalso()
    rot = Roteiro({})
    guard = Guard(spec, rot, relogio=rel, rng=random.Random(1))  # noqa: S311
    res = await Pipeline(spec, ArquivoFetcher(), relogio_iso, guard=guard).run([ARQ1, ARQ1])
    assert res.outcome == "ok"
    assert (rot.urls, rel.dormidas, res.requisicoes) == ([], [], [])
    assert res.orcamento is not None and res.orcamento["requisicoes_run"] == 0
    assert [p.tipo for p in res.paginas] == ["ok", "ok"]


async def test_file_passa_pelos_marcadores_de_bloqueio() -> None:
    from scraper_engine.fetch import ArquivoFetcher

    spec = spec_toy(fetch={"guards": {"block_markers": ["douglas adams"]}})
    res = await Pipeline(spec, ArquivoFetcher(), relogio_iso).run([ARQ1])
    assert res.outcome == "failed"
    assert res.paginas[0].tipo == "blocked"
    assert res.itens == []


# ---------------------------------------------------------------- expect (D65, D66)


async def test_http_ok_completo() -> None:
    res, rot, _ = await roda([P1, P2], {P1: [ok(P1)], P2: [ok(P2)]})
    assert (res.outcome, res.stop_reason) == ("ok", "completed")
    assert [r.tipo for r in res.requisicoes] == ["ok", "ok"]
    assert len(res.itens) == 4


async def test_razao_de_validos_abaixo_do_minimo_e_layout_broken_e_mantem_os_itens() -> None:
    livros = [livro(1), livro(2, valido=False), livro(3, valido=False)]
    res, rot, _ = await roda([P1], {P1: [pagina(P1, livros)]})
    assert res.outcome == "partial"  # D66 segue a D60: há itens e houve erro
    assert [i["id"] for i in res.itens] == ["1"]
    assert res.paginas[0].tipo == "layout_broken"
    assert "min_valid_ratio" in (res.paginas[0].erro or "")
    assert rot.urls == [P1]  # layout_broken não é retentado
    assert res.disjuntor is not None and res.disjuntor["falhas"] == {"layout_broken": 1}


async def test_min_valid_ratio_configuravel() -> None:
    livros = [livro(1), livro(2, valido=False), livro(3, valido=False)]
    spec = spec_toy(expect={"min_valid_ratio": 0.3})
    res, _, _ = await roda([P1], {P1: [pagina(P1, livros)]}, spec=spec)
    assert res.outcome == "ok"


@pytest.mark.parametrize(
    ("total", "esperado"), [(5, "failed"), (None, "failed"), (0, "ok_empty_verified")]
)
async def test_pagina_vazia(total: int | None, esperado: str) -> None:
    res, _, _ = await roda([P1], {P1: [pagina(P1, [], total=total)]})
    assert res.outcome == esperado
    if esperado == "failed":
        assert res.paginas[0].tipo == "layout_broken"


async def test_pagina_vazia_com_total_mais_outra_com_itens_e_parcial() -> None:
    res, _, _ = await roda([P1, P2], {P1: [ok(P1)], P2: [pagina(P2, [], total=7)]})
    assert res.outcome == "partial"


async def test_payload_ausente_e_retentado_uma_vez() -> None:
    res, rot, _ = await roda([P1], {P1: [bruta(P1, 200, b"<html></html>")]})
    assert res.outcome == "failed"
    assert rot.urls == [P1, P1]
    assert res.falhas_por_tipo == {"payload_missing": 2}
    assert (res.paginas[0].erro or "").startswith("extração:")


async def test_payload_ausente_e_depois_ok() -> None:
    res, rot, _ = await roda([P1], {P1: [bruta(P1, 200, b"<html></html>"), ok(P1)]})
    assert res.outcome == "ok"
    assert [r.tentativa for r in res.requisicoes] == [1, 2]


@pytest.mark.parametrize(("total", "avisa"), [(50, True), (None, True), (1, False)])
async def test_below_min_e_aviso_e_nao_muda_o_desfecho(total: int | None, avisa: bool) -> None:
    spec = spec_toy(expect={"min_items": 5})
    res, _, _ = await roda([P1], {P1: [pagina(P1, [livro(1)], total=total)]}, spec=spec)
    assert res.outcome == "ok"
    assert res.avisos == ({"below_min": 1} if avisa else {})


async def test_min_items_desligado_por_padrao() -> None:
    res, _, _ = await roda([P1], {P1: [pagina(P1, [livro(1)])]})
    assert res.avisos == {}


# ---------------------------------------------------------------- desfechos e stop_reason


async def test_skipped_breaker_quando_o_disjuntor_ja_esta_aberto() -> None:
    store, rel = MemoriaHealthStore(), RelogioFalso()
    bloqueio = {P1: [bruta(P1, 403)], P2: [bruta(P2, 403)]}
    res1, _, _ = await roda([P1, P2], bloqueio, store=store, relogio=rel)
    assert (res1.outcome, res1.stop_reason) == ("failed", "completed")
    assert res1.disjuntor is not None and res1.disjuntor["estado"] == "aberto"
    res2, rot2, _ = await roda([P1], {P1: [ok(P1)]}, store=store, relogio=rel)
    assert (res2.outcome, res2.stop_reason) == ("skipped_breaker", "breaker")
    assert (res2.paginas, rot2.urls, res2.requisicoes) == ([], [], [])
    assert res2.erros and "disjuntor" in res2.erros[0]


async def test_disjuntor_abrindo_no_meio_da_run_para_com_breaker() -> None:
    passos = {P1: [bruta(P1, 403)], P2: [bruta(P2, 403)], P3: [ok(P3)]}
    res, rot, _ = await roda([P1, P2, P3], passos)
    assert (res.outcome, res.stop_reason) == ("failed", "breaker")
    assert rot.urls == [P1, P2]
    assert res.falhas_por_tipo == {"blocked": 2}


async def test_skipped_budget_por_hora() -> None:
    store, rel = MemoriaHealthStore(), RelogioFalso()
    spec = spec_toy(fetch={"rate_limit": {"max_requests_per_hour": 1}})
    res1, _, _ = await roda([P1], {P1: [ok(P1)]}, spec=spec, store=store, relogio=rel)
    assert res1.outcome == "ok"
    res2, rot2, _ = await roda([P1], {P1: [ok(P1)]}, spec=spec, store=store, relogio=rel)
    assert (res2.outcome, res2.stop_reason) == ("skipped_budget", "budget")
    assert rot2.urls == []
    assert res2.disjuntor is not None and res2.disjuntor["falhas"] == {}


@pytest.mark.parametrize(("primeira", "esperado"), [("ok", "partial"), ("404", "failed")])
async def test_orcamento_por_run_interrompe(primeira: str, esperado: str) -> None:
    spec = spec_toy(fetch={"rate_limit": {"max_requests_per_run": 1}})
    p1 = ok(P1) if primeira == "ok" else bruta(P1, 404)
    res, rot, _ = await roda([P1, P2], {P1: [p1], P2: [ok(P2)]}, spec=spec)
    assert (res.outcome, res.stop_reason) == (esperado, "budget")
    assert rot.urls == [P1]
    assert any("orçamento da run" in e for e in res.erros)


async def test_retry_after_longo_para_a_run_com_error() -> None:
    passos = {P1: [ok(P1)], P2: [bruta(P2, 429, headers={"Retry-After": "3600"})], P3: [ok(P3)]}
    res, rot, _ = await roda([P1, P2, P3], passos)
    assert (res.outcome, res.stop_reason) == ("partial", "error")
    assert rot.urls == [P1, P2]


async def test_falha_de_pagina_nao_impede_as_seguintes() -> None:
    res, rot, _ = await roda([P1, P2], {P1: [bruta(P1, 404)], P2: [ok(P2)]})
    assert (res.outcome, res.stop_reason) == ("partial", "completed")
    assert [p.status for p in res.paginas] == [404, 200]
    assert res.erros == [f"{P1}: HTTP 404"]


async def test_robots_strict_indisponivel_falha_sem_buscar_paginas() -> None:
    spec = spec_toy(robots_policy="strict")
    res, rot, _ = await roda([P1], {ROBOTS: [bruta(ROBOTS, 503)], P1: [ok(P1)]}, spec=spec)
    assert (res.outcome, res.stop_reason) == ("failed", "error")
    assert rot.urls == [ROBOTS] * 3
    assert res.paginas == []
    assert "robots.txt" in res.erros[0]


async def test_robots_strict_proibe_uma_url_e_segue() -> None:
    spec = spec_toy(robots_policy="strict")
    robots = bruta(ROBOTS, 200, b"User-agent: *\nDisallow: /livros?p=1\n")
    res, rot, _ = await roda([P1, P2], {ROBOTS: [robots], P2: [ok(P2)]}, spec=spec)
    assert res.outcome == "partial"
    assert rot.urls == [ROBOTS, P2]
    assert (res.paginas[0].status, res.paginas[0].tipo) == (None, None)
    assert "robots.txt proíbe" in (res.paginas[0].erro or "")


async def test_robots_ignore_vai_para_o_log(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level("INFO", logger="scraper_engine")
    await roda([P1], {P1: [ok(P1)]})
    assert any("robots_policy ignore" in r.getMessage() for r in caplog.records)


# ---------------------------------------------------------------- CLI


def _toy(nome: str) -> VerticalRegistrada:
    sys.path.insert(0, str(TOY))
    try:
        ep = EntryPoint(name="livros", value="livros_brinquedo:VERTICAL", group=GRUPO_VERTICAIS)
        return descobrir_vertical(nome, [ep])
    finally:
        sys.path.remove(str(TOY))


def _cli(
    *args: str, passos: dict[str, list[FetchResult]] | None = None
) -> tuple[int, list[dict[str, Any]], list[dict[str, Any]], Roteiro]:
    out, err = io.BytesIO(), io.StringIO()
    rot = Roteiro(passos or {})
    codigo = main(
        ["scrape", "--spec", str(SPEC), *args],
        stdout=out,
        stderr=err,
        stdin=io.StringIO(""),
        carregar_vertical=_toy,
        fetcher_http=rot,
        relogio=RelogioFalso(),
        rng=random.Random(1),  # noqa: S311
    )
    itens = [json.loads(x) for x in out.getvalue().decode("utf-8").splitlines()]
    return codigo, itens, [json.loads(x) for x in err.getvalue().splitlines()], rot


def _stats(err: list[dict[str, Any]]) -> dict[str, Any]:
    achados = [r for r in err if r.get("tipo") == "estatisticas"]
    assert len(achados) == 1
    return achados[0]


def test_cli_http_e_file_na_mesma_run_com_estatisticas_da_s5a() -> None:
    codigo, itens, err, rot = _cli(
        "--url", P1, "--url", ARQ1, passos={ROBOTS: [bruta(ROBOTS, 404)], P1: [ok(P1)]}
    )
    assert codigo == 0
    assert rot.urls == [ROBOTS, P1]  # livros.yaml é strict: busca o robots.txt
    assert len(itens) == 4
    st = _stats(err)
    assert (st["outcome"], st["stop_reason"], st["robots_policy"]) == ("ok", "completed", "strict")
    assert st["estado_saude"] == "memoria_do_processo"
    assert [p["tipo"] for p in st["paginas"]] == ["ok", "ok"]
    assert [r["url"] for r in st["requisicoes"]] == [ROBOTS, P1]
    assert set(st["requisicoes"][0]) == {
        "url",
        "status_http",
        "tipo",
        "duracao_ms",
        "bytes",
        "tentativa",
        "espera_s",
        "multiplicador",
    }
    assert st["requisicoes"][0]["tipo"] == "client_error"
    assert st["falhas_por_tipo"] == {"client_error": 1}
    assert st["disjuntor"] == {
        "estado": "fechado",
        "falhas": {},
        "aberturas": 0,
        "aberto_ate": None,
    }
    assert st["espacamento"] == {"livraria.example": 1.0}
    assert st["orcamento"]["requisicoes_run"] == 2
    assert st["avisos"] == {}


def test_cli_so_file_tem_estatisticas_de_fetch_vazias() -> None:
    codigo, _, err, rot = _cli("--url", ARQ1)
    assert codigo == 0
    st = _stats(err)
    assert (st["requisicoes"], st["falhas_por_tipo"], st["disjuntor"]) == ([], {}, None)
    assert st["stop_reason"] == "completed"
    assert rot.urls == []


def test_cli_bloqueio_http_sai_2() -> None:
    passos = {ROBOTS: [bruta(ROBOTS, 404)], P1: [bruta(P1, 403)]}
    codigo, itens, err, _ = _cli("--url", P1, passos=passos)
    st = _stats(err)
    assert (codigo, itens, st["outcome"]) == (2, [], "failed")
    assert st["falhas_por_tipo"] == {"client_error": 1, "blocked": 1}
    assert st["paginas"][0]["tipo"] == "blocked"


def test_cli_robots_indisponivel_sai_2_com_stop_reason_error() -> None:
    codigo, _, err, rot = _cli("--url", P1, passos={ROBOTS: [bruta(ROBOTS, 500)]})
    st = _stats(err)
    assert (codigo, st["outcome"], st["stop_reason"]) == (2, "failed", "error")
    assert P1 not in rot.urls


def test_cli_parcial_http_sai_1() -> None:
    passos = {ROBOTS: [bruta(ROBOTS, 404)], P1: [ok(P1)], P2: [bruta(P2, 404)]}
    codigo, itens, err, _ = _cli("--url", P1, "--url", P2, passos=passos)
    assert (codigo, len(itens), _stats(err)["outcome"]) == (1, 2, "partial")


def test_cli_log_level_warning_esconde_info() -> None:
    _, _, err_info, _ = _cli("--url", ARQ1)
    assert any(r.get("nivel") == "INFO" for r in err_info)
    codigo, _, err, _ = _cli("--url", ARQ1, "--log-level", "warning")
    assert codigo == 0
    assert not any(r.get("nivel") == "INFO" for r in err)
    assert _stats(err)["outcome"] == "ok"  # as estatísticas não dependem do nível


def test_cli_log_level_invalido_sai_2() -> None:
    codigo, itens, err, _ = _cli("--url", ARQ1, "--log-level", "VERBOSO")
    assert (codigo, itens) == (2, [])
    assert any("--log-level" in r.get("mensagem", "") for r in err)


@pytest.mark.parametrize("url", ["https://outra.example/livros", "http:///sem-host"])
def test_cli_http_fora_dos_hosts_e_erro_de_uso(url: str) -> None:
    codigo, _, err, rot = _cli("--url", url)
    assert codigo == 2
    assert rot.urls == []
    assert not any(r.get("tipo") == "estatisticas" for r in err)
