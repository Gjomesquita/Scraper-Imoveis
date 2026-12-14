"""API pública de execução (D101): ``executar_fonte``, ``RunResult.estatisticas`` e os campos
novos de ``VerticalRegistrada``. Sem rede: ``FakeFetcher`` sobre as páginas da vertical de
brinquedo."""

from __future__ import annotations

import io
import json
import random
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
import yaml
from scraper_engine import (
    ESTADO_SAUDE,
    FakeFetcher,
    HealthStore,
    MemoriaHealthStore,
    ParamsError,
    VerticalRegistrada,
    executar_fonte,
    monta_buscas,
)
from scraper_engine.cli import CODIGO_POR_OUTCOME, main
from scraper_engine.result import Requisicao, RunResult
from scraper_engine.spec import parse_spec
from scraper_engine.spec.models import SourceSpec

TOY = Path(__file__).parent / "fixtures" / "toy"
SPEC_YAML = TOY / "livros.yaml"
BASE = "https://livraria.example/livros"
SEARCH: dict[str, Any] = {
    "path": ["{genero}"],
    "maps": {"genero": {"ficcao": "generos/ficcao", "tecnico": "generos/tecnico"}},
}
RELOGIO_FIXO = datetime(2026, 12, 11, 12, 0, 0, tzinfo=UTC)


class RelogioFalso:
    """``dormir`` só avança o tempo e anota a espera (S2, 9.1; D104 item 8)."""

    def __init__(self, t: float = RELOGIO_FIXO.timestamp()) -> None:
        self.t = t
        self.dormidas: list[float] = []

    def agora(self) -> float:
        return self.t

    async def dormir(self, segundos: float) -> None:
        self.dormidas.append(segundos)
        self.t += max(0.0, segundos)


def _sem_espera() -> dict[str, Any]:
    """``relogio`` e ``rng`` injetados: o espaçamento entre páginas não espera de verdade."""
    return {"relogio": RelogioFalso(), "rng": random.Random(1)}  # noqa: S311


@pytest.fixture(autouse=True)
def _toy_importavel(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.syspath_prepend(str(TOY))


def _vertical() -> VerticalRegistrada:
    import livros_brinquedo

    reg = livros_brinquedo.VERTICAL
    assert isinstance(reg, VerticalRegistrada)
    return reg


def _spec(**mudancas: Any) -> SourceSpec:
    dados: dict[str, Any] = yaml.safe_load(SPEC_YAML.read_text(encoding="utf-8"))
    dados["robots_policy"] = "ignore"
    dados.update(
        {
            "search": SEARCH,
            "pagination": {"param": "p", "start": 1, "max_pages": 3},
            "identity": "id",
        }
    )
    dados.update(mudancas)
    return parse_spec(dados)


def _fetcher(spec: SourceSpec, params: dict[str, Any]) -> FakeFetcher:
    """Página 1 e 2 da vertical de brinquedo nas URLs paginadas da primeira busca."""
    (busca,) = monta_buscas(spec, params)
    p1, p2 = (TOY / "pagina_1.html"), (TOY / "pagina_2.html")
    return FakeFetcher(
        {
            busca.url: p1,
            busca.url + ("&" if "?" in busca.url else "?") + "p=1": p1,
            busca.url + ("&" if "?" in busca.url else "?") + "p=2": p2,
        }
    )


async def test_executa_com_vertical_pos_processadores_e_schema() -> None:
    spec, params = _spec(), {"genero": "ficcao"}
    res = await executar_fonte(
        spec,
        params,
        vertical=_vertical(),
        fetcher=_fetcher(spec, params),
        clock=lambda: RELOGIO_FIXO,
        **_sem_espera(),
    )
    assert isinstance(res, RunResult)
    assert res.itens, res.erros
    assert all("centavos_por_pagina" in i for i in res.itens)  # pós-processador da vertical
    assert res.erros_schema == {}
    assert res.buscas and res.buscas[0].url.endswith("/generos/ficcao")


async def test_sem_vertical_roda_bruto_sem_validar_params() -> None:
    spec = _spec()
    params = {"genero": "ficcao", "chave_que_o_modelo_recusaria": 1}
    res = await executar_fonte(
        spec, params, vertical=None, fetcher=_fetcher(spec, {"genero": "ficcao"}), **_sem_espera()
    )
    assert res.itens
    assert all("centavos_por_pagina" not in i for i in res.itens)  # sem pós-processadores


async def test_max_pages_limita_as_paginas() -> None:
    spec, params = _spec(), {"genero": "ficcao"}
    fetcher = _fetcher(spec, params)
    res = await executar_fonte(spec, params, vertical=_vertical(), fetcher=fetcher, max_pages=1)
    assert res.n_paginas == 1
    assert res.buscas[0].stop_reason == "max_pages"
    assert res.stop_reason == "max_pages"


async def test_relogio_e_rng_injetados_chegam_ao_guard_sem_espera_real() -> None:
    """D104 item 8: várias páginas, o espaçamento passa pelo relógio falso e não pelo real."""
    spec, params = _spec(), {"genero": "ficcao"}
    relogio = RelogioFalso()
    inicio = time.monotonic()
    res = await executar_fonte(
        spec,
        params,
        vertical=_vertical(),
        fetcher=_fetcher(spec, params),
        relogio=relogio,
        rng=random.Random(7),  # noqa: S311
    )
    assert time.monotonic() - inicio < 5  # sem relógio injetado, cada página espera ~7 s ou mais
    assert res.n_paginas >= 2, res.erros
    espera = [s for s in relogio.dormidas if s > 0]
    assert espera, "o espaçamento entre páginas deveria ter passado pelo relógio falso"
    assert all(s >= spec.fetch.rate_limit.min_delay_s for s in espera)
    assert relogio.t > RELOGIO_FIXO.timestamp()
    # Mesmo rng (semente) -> mesmas esperas: o jitter vem do rng injetado.
    outro = RelogioFalso()
    await executar_fonte(
        spec,
        params,
        vertical=_vertical(),
        fetcher=_fetcher(spec, params),
        relogio=outro,
        rng=random.Random(7),  # noqa: S311
    )
    assert outro.dormidas == relogio.dormidas


async def test_params_invalidos_levantam_params_error() -> None:
    spec = _spec()
    with pytest.raises(ParamsError, match="ParamsLivros"):
        await executar_fonte(
            spec, {"genero": "inexistente"}, vertical=_vertical(), fetcher=FakeFetcher({})
        )


async def test_spec_sem_search_e_params_error() -> None:
    dados: dict[str, Any] = yaml.safe_load(SPEC_YAML.read_text(encoding="utf-8"))
    with pytest.raises(ParamsError, match="search"):
        await executar_fonte(parse_spec(dados), {}, vertical=None, fetcher=FakeFetcher({}))


async def test_sem_fetcher_cria_curl_da_spec_e_fecha(monkeypatch: pytest.MonkeyPatch) -> None:
    criados: list[Any] = []

    class CurlFalso:
        def __init__(self, **kw: Any) -> None:
            self.kw, self.fechado = kw, False
            criados.append(self)
            self.interno = FakeFetcher({})

        async def fetch(self, url: str) -> Any:
            return await self.interno.fetch(url)

        async def fechar(self) -> None:
            self.fechado = True

    monkeypatch.setattr("scraper_engine.execucao.CurlCffiFetcher", CurlFalso)
    spec = _spec()
    res = await executar_fonte(spec, {"genero": "ficcao"}, vertical=_vertical())
    assert res.outcome == "failed"  # o dublê responde 404
    (curl,) = criados
    assert curl.kw == {"impersonate": spec.fetch.impersonate, "timeout_s": spec.fetch.timeout_s}
    assert curl.fechado


# ------------------------------------------------------- HealthStore injetado (D106)


class StoreEspiao(MemoriaHealthStore):
    """Store em memória que anota ``registra_requisicao`` e se diz ``sqlite`` (D106 item 5)."""

    estado_saude = "sqlite"

    def __init__(self) -> None:
        super().__init__()
        self.registros: list[tuple[str, str, float]] = []
        self.concluidas: list[tuple[str, Requisicao]] = []

    def registra_requisicao(self, fonte: str, dominio: str, em: float) -> None:
        self.registros.append((fonte, dominio, em))
        super().registra_requisicao(fonte, dominio, em)

    def conclui_requisicao(self, fonte: str, requisicao: Requisicao) -> None:
        self.concluidas.append((fonte, requisicao))


HOST = "livraria.example"


async def test_store_injetado_e_o_usado_e_o_estado_atravessa_chamadas() -> None:
    spec, params = _spec(), {"genero": "ficcao"}
    store: HealthStore = MemoriaHealthStore()
    relogio = RelogioFalso()
    rng = random.Random(3)  # noqa: S311
    r1 = await executar_fonte(
        spec,
        params,
        vertical=_vertical(),
        fetcher=_fetcher(spec, params),
        relogio=relogio,
        rng=rng,
        store=store,
    )
    assert r1.requisicoes, r1.erros
    assert store.pacer(HOST).proxima_em > RELOGIO_FIXO.timestamp()
    r2 = await executar_fonte(
        spec,
        params,
        vertical=_vertical(),
        fetcher=_fetcher(spec, params),
        relogio=relogio,
        rng=rng,
        store=store,
    )
    total = len(r1.requisicoes) + len(r2.requisicoes)
    assert r2.orcamento is not None
    assert r2.orcamento["requisicoes_hora"][HOST] == total  # o orçamento por hora somou as duas
    assert r2.orcamento["requisicoes_run"] == len(r2.requisicoes)  # o da run, não
    assert store.requisicoes_desde(HOST, 0.0) == total


async def test_sem_store_cada_chamada_tem_memoria_propria() -> None:
    spec, params = _spec(), {"genero": "ficcao"}
    relogio = RelogioFalso()
    await executar_fonte(
        spec, params, vertical=_vertical(), fetcher=_fetcher(spec, params), relogio=relogio
    )
    r2 = await executar_fonte(
        spec, params, vertical=_vertical(), fetcher=_fetcher(spec, params), relogio=relogio
    )
    assert r2.orcamento is not None
    assert r2.orcamento["requisicoes_hora"][HOST] == len(r2.requisicoes)
    st = r2.estatisticas(fonte=spec.source, vertical=spec.vertical)
    assert st["estado_saude"] == ESTADO_SAUDE == "memoria_do_processo"


async def test_registra_requisicao_recebe_fonte_dominio_e_o_em_da_requisicao() -> None:
    spec, params = _spec(), {"genero": "ficcao"}
    store = StoreEspiao()
    res = await executar_fonte(
        spec,
        params,
        vertical=_vertical(),
        fetcher=_fetcher(spec, params),
        store=store,
        **_sem_espera(),
    )
    assert res.requisicoes, res.erros
    assert store.registros == [(spec.source, HOST, r.em) for r in res.requisicoes]
    ems = [r.em for r in res.requisicoes]
    assert ems == sorted(ems) and ems[0] >= RELOGIO_FIXO.timestamp()
    assert "em" not in res.requisicoes[0].como_dict()  # nomes das estatísticas: D69


async def test_conclui_requisicao_recebe_cada_requisicao_completa() -> None:
    """D109: depois de cada tentativa o store recebe a ``Requisicao`` completa, na ordem."""
    spec, params = _spec(), {"genero": "ficcao"}
    store = StoreEspiao()
    res = await executar_fonte(
        spec,
        params,
        vertical=_vertical(),
        fetcher=_fetcher(spec, params),
        store=store,
        **_sem_espera(),
    )
    assert res.requisicoes, res.erros
    assert store.concluidas == [(spec.source, r) for r in res.requisicoes]
    assert all(r.tipo and r.tentativa >= 1 for _, r in store.concluidas)


async def test_estado_saude_das_estatisticas_vem_do_store() -> None:
    spec, params = _spec(), {"genero": "ficcao"}
    res = await executar_fonte(
        spec,
        params,
        vertical=_vertical(),
        fetcher=_fetcher(spec, params),
        store=StoreEspiao(),
        **_sem_espera(),
    )
    assert res.estatisticas(fonte=spec.source, vertical=spec.vertical)["estado_saude"] == "sqlite"


# ------------------------------------------------------------------ estatísticas


def test_estatisticas_tem_o_formato_do_cli_e_o_codigo_de_saida() -> None:
    res = RunResult()
    st = res.estatisticas(fonte="f", vertical="v")
    assert (st["tipo"], st["fonte"], st["vertical"], st["bruto"]) == (
        "estatisticas",
        "f",
        "v",
        False,
    )
    assert st["codigo_saida"] == CODIGO_POR_OUTCOME[res.outcome]
    assert st["estado_saude"] == "memoria_do_processo"
    assert res.estatisticas(fonte="f", vertical="v", bruto=True)["bruto"] is True
    json.dumps(st)


def test_estatisticas_igual_ao_que_o_cli_imprime() -> None:
    saida, erro = io.BytesIO(), io.StringIO()
    codigo = main(
        ["scrape", "--spec", str(SPEC_YAML), "--url", (TOY / "pagina_1.html").as_uri()],
        stdout=saida,
        stderr=erro,
        stdin=io.StringIO(),
        carregar_vertical=lambda _nome: _vertical(),
    )
    impressa = [
        r for r in map(json.loads, erro.getvalue().splitlines()) if r.get("tipo") == "estatisticas"
    ]
    assert len(impressa) == 1
    assert impressa[0]["codigo_saida"] == codigo == 0


async def test_estatisticas_de_run_real_leva_robots_policy_da_spec() -> None:
    spec, params = _spec(robots_policy="ignore"), {"genero": "ficcao"}
    res = await executar_fonte(
        spec, params, vertical=_vertical(), fetcher=_fetcher(spec, params), **_sem_espera()
    )
    st = res.estatisticas(fonte=spec.source, vertical=spec.vertical)
    assert st["robots_policy"] == "ignore"
    assert st["itens"] == len(res.itens)
    assert [b["url"] for b in st["buscas"]] == [b.url for b in res.buscas]


# ------------------------------------------------- campos novos da VerticalRegistrada


def test_vertical_registrada_campos_novos_tem_padrao_vazio() -> None:
    reg = VerticalRegistrada(vertical_yaml=TOY / "livros.vertical.yaml")
    assert (reg.nome, reg.pasta_specs, reg.fontes) == ("", None, ())


def test_vertical_registrada_normaliza_pasta_e_fontes() -> None:
    reg = VerticalRegistrada(
        vertical_yaml=str(TOY / "livros.vertical.yaml"),  # type: ignore[arg-type]
        nome="Livros",
        pasta_specs=str(TOY),  # type: ignore[arg-type]
        fontes=["livros.yaml", Path("outra.yaml")],  # type: ignore[list-item]
    )
    assert reg.pasta_specs == TOY
    assert reg.fontes == ("livros.yaml", "outra.yaml")


def test_vertical_registrada_recusa_fontes_como_texto_unico() -> None:
    with pytest.raises(TypeError, match="fontes"):
        VerticalRegistrada(vertical_yaml=TOY / "livros.vertical.yaml", fontes="livros.yaml")
