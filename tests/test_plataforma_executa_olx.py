"""S6 ponta a ponta: catálogo sincronizado das specs reais e monitoramento da OLX executado
pelo motor com ``FakeFetcher``, gravado no SQLite (D97 a D103).

Fica na raiz porque cruza pacotes: a plataforma não importa a vertical (D55), mas o teste
precisa dela (``scraper_imoveis``, descoberta pelo entry point) e das fixtures da OLX.

**Sem rede.** Cada fonte recebe um ``FakeFetcher`` com URLs ``https://www.olx.com.br/...``
sintéticas; a criação de uma sessão HTTP real (``curl_cffi``) é barrada (como no
``engine/tests/conftest.py``). O relógio do motor é o ``agora`` de cada rodada. Cada busca tem
uma só página, então o ``Guard`` não dorme.

``min_bytes`` (D76): a spec exige 200000 bytes por página; as fixtures reduzidas são menores.
Cada corpo servido é completado com um comentário HTML, sem mudar a spec (como em
``verticals/imoveis/tests/test_imoveis_busca.py``). ``pageIndex`` (D91) vira o pedido.

A fixture ``slot_sem_listid`` tem 5 aluguéis e ``totalOfAds`` 5: a busca termina em
``completed``, o que é preciso para o sumiço (D98). Os 5 são servidos como de Santos (2 deles
são de outras cidades na fixture): o monitoramento tem uma cidade, e a busca é uma por cidade
(D121 item 1), com o filtro de cidade como garantia (D120 item 2).
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from functools import partial
from pathlib import Path

import pytest
from scraper_engine import FakeFetcher, ParamsError, VerticalError, load_spec, valida_params
from scraper_imoveis import VERTICAL, ParamsImoveis
from scraper_platform.catalogo_motor import sincronizar_catalogo_da_vertical
from scraper_platform.db import abrir, migrar
from scraper_platform.executor import (
    CatalogoDesatualizadoError,
    SemFonteAtivaError,
    executar_monitoramento,
    executar_monitoramento_async,
)
from scraper_platform.store import (
    NovoMonitoramento,
    ResumoVerificacao,
    criar_monitoramento,
    listar_eventos,
    listar_sumidos,
    obter_monitoramento,
)

RAIZ = Path(__file__).resolve().parent.parent
FIXTURES = RAIZ / "verticals" / "imoveis" / "tests" / "fixtures" / "olx"
SPEC = RAIZ / "verticals" / "imoveis" / "src" / "scraper_imoveis" / "sources" / "olx-imoveis.yaml"
VERTICAL_YAML = SPEC.parent.parent / "vertical.yaml"
MIN_BYTES = load_spec(SPEC).fetch.guards.min_bytes
URL = "https://www.olx.com.br/imoveis/aluguel/estado-sp/santos"
T0 = datetime(2026, 12, 7, 12, 0, 0, tzinfo=UTC)
_PAGE_INDEX = re.compile(rb'pageIndex\\":\d+')


#: A cidade do monitoramento (D120 item 1); a busca vai a ``URL`` (D121 item 1).
SANTOS = [{"uf": "SP", "nome": "Santos"}]
#: Trocas que deixam os 5 anúncios de ``slot_sem_listid`` em Santos.
EM_SANTOS = (
    ('municipality\\":\\"Piracicaba', 'municipality\\":\\"Santos'),
    ('municipality\\":\\"São Paulo', 'municipality\\":\\"Santos'),
)


@pytest.fixture(autouse=True)
def _sem_rede(monkeypatch: pytest.MonkeyPatch) -> None:
    """Salvaguarda do ``engine/tests/conftest.py``: nenhuma sessão HTTP real."""

    def recusa(*_: object, **__: object) -> None:
        raise AssertionError("teste tentou criar uma sessão HTTP real (curl_cffi)")

    monkeypatch.setattr("scraper_engine.fetch.curl._SessaoCurl.__init__", recusa)


def em(minutos: int) -> datetime:
    return T0 + timedelta(minutes=minutos)


def pagina(*trocas: tuple[str, str]) -> bytes:
    """Página ``slot_sem_listid`` servida como página 1, com trocas de texto e acolchoada."""
    corpo = (FIXTURES / "slot_sem_listid" / "page.html").read_bytes()
    for de, para in trocas:
        assert corpo.count(de.encode()) == 1, de
        corpo = corpo.replace(de.encode(), para.encode())
    corpo, n = _PAGE_INDEX.subn(b'pageIndex\\":1', corpo)
    assert n == 1
    enchimento = b"." * max(0, MIN_BYTES - len(corpo))
    return corpo + b"<!-- enchimento de teste: min_bytes da spec (D76) " + enchimento + b" -->"


PAGINA_1 = pagina(*EM_SANTOS)
#: Página 2: o anúncio ...05 some, o ...99 é novo e o ...02 baixa de R$ 8.496 para R$ 7.000.
PAGINA_2 = pagina(
    *EM_SANTOS,
    ('listId\\":9000000005', 'listId\\":9000000099'),
    ('priceValue\\":\\"R$ 8.496', 'priceValue\\":\\"R$ 7.000'),
)


@pytest.fixture
def conn(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    c = abrir(tmp_path / "produto.db")
    migrar(c, agora=T0)
    yield c
    c.close()


@pytest.fixture
def mon(conn: sqlite3.Connection) -> int:
    sincronizar_catalogo_da_vertical(conn, "imoveis", agora=T0)
    params = valida_params(ParamsImoveis, {"finalidade": "aluguel", "cidades": SANTOS})
    return criar_monitoramento(
        conn,
        NovoMonitoramento(
            vertical_slug="imoveis", titulo="Aluguel SP", frequencia_min=60, parametros=params
        ),
        agora=T0,
    )


class RelogioFalso:
    """Relógio do ``Guard`` parado em ``inicio``; ``dormir`` avança sem esperar (D108 item 10).

    O espaçamento e o disjuntor ficam no banco (D106): com o relógio real, a segunda rodada
    esperaria de verdade o atraso gravado pela primeira.
    """

    def __init__(self, inicio: datetime) -> None:
        self.t = inicio.timestamp()

    def agora(self) -> float:
        return self.t

    async def dormir(self, segundos: float) -> None:
        self.t += max(0.0, segundos)


def roda(
    conn: sqlite3.Connection, mon: int, corpo: bytes | None, minutos: int
) -> tuple[ResumoVerificacao, FakeFetcher]:
    """Uma verificação; ``corpo`` ``None`` = o servidor responde 404 (falha da fonte)."""
    fetcher = FakeFetcher({} if corpo is None else {URL: corpo})
    resumo = executar_monitoramento(
        conn,
        mon,
        origem="manual",
        agora=em(minutos),
        fetcher=fetcher,
        clock=lambda: em(minutos),
        relogio=RelogioFalso(em(minutos)),
    )
    return resumo, fetcher


def _hash_lf(caminho: Path) -> str:
    """SHA-256 com fim de linha normalizado (D105 item 1)."""
    return hashlib.sha256(caminho.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def codigos(conn: sqlite3.Connection, mon: int, n: int | None = None) -> list[str]:
    return sorted(s.codigo_na_fonte for s in listar_sumidos(conn, mon, n))


# ---------------------------------------------------------------- catálogo


def test_sincroniza_o_catalogo_das_specs_reais(conn: sqlite3.Connection) -> None:
    r = sincronizar_catalogo_da_vertical(conn, "imoveis", agora=T0)
    assert r.vertical_alterada is True
    assert r.fontes_alteradas == ["olx-imoveis"]
    vt = conn.execute("SELECT * FROM vertical").fetchall()
    assert [(v["slug"], v["nome"], v["schema_versao"]) for v in vt] == [("imoveis", "Imóveis", 1)]
    assert vt[0]["schema_hash"] == _hash_lf(VERTICAL_YAML)
    (f,) = conn.execute(
        "SELECT f.*, d.host FROM fonte f JOIN dominio d ON d.id = f.dominio_id"
    ).fetchall()
    assert (f["slug"], f["nome"], f["host"]) == ("olx-imoveis", "OLX Imóveis", "www.olx.com.br")
    assert (f["url_base"], f["spec_arquivo"]) == (
        "https://www.olx.com.br/imoveis",
        "olx-imoveis.yaml",
    )
    assert f["spec_hash"] == _hash_lf(SPEC)
    assert (f["robots_policy"], f["spec_verificada_em"], f["ativa"]) == (
        "ignore",
        "2026-12-12",
        1,
    )
    tipos = {t["slug"]: t["nome"] for t in conn.execute("SELECT slug, nome FROM tipo_imovel")}
    assert tipos == {
        "apartamento": "Apartamento",
        "casa": "Casa",
        "terreno": "Terreno",
        "comercial": "Comercial",
        "outro": "Outro",
    }


def test_sincronizacao_e_idempotente_e_preserva_fonte_desativada(conn: sqlite3.Connection) -> None:
    sincronizar_catalogo_da_vertical(conn, "imoveis", agora=T0)
    consulta = "SELECT slug, nome, url_base, spec_hash, ativa FROM fonte"
    antes = [tuple(r) for r in conn.execute(consulta)]
    r = sincronizar_catalogo_da_vertical(conn, "imoveis", agora=em(60), vertical=VERTICAL)
    assert (r.fontes_alteradas, r.vertical_alterada) == ([], False)
    assert [tuple(x) for x in conn.execute(consulta)] == antes
    conn.execute("UPDATE fonte SET ativa = 0")
    sincronizar_catalogo_da_vertical(conn, "imoveis", agora=em(120))
    assert conn.execute("SELECT ativa FROM fonte").fetchone()["ativa"] == 0


def test_vertical_nao_instalada_e_erro() -> None:
    conn = sqlite3.connect(":memory:")
    with pytest.raises(VerticalError, match="não instalada"):
        sincronizar_catalogo_da_vertical(conn, "carros", agora=T0)


# ---------------------------------------------------------------- execução ponta a ponta


def test_baseline_silencioso_e_depois_so_o_que_mudou(conn: sqlite3.Connection, mon: int) -> None:
    r1, f1 = roda(conn, mon, PAGINA_1, 0)
    assert f1.calls == [URL]
    assert (r1.status, r1.baseline, r1.paginas, r1.itens_validos) == ("ok", True, 1, 5)
    assert (r1.novos, r1.quedas, r1.reaparecidos, r1.itens_invalidos) == (0, 0, 0, 0)
    assert listar_eventos(conn, mon) == []
    assert conn.execute("SELECT COUNT(*) FROM presenca").fetchone()[0] == 5
    # D109: o log de requisições é gravado pelo HealthStore da plataforma durante a run; o
    # resumo de saúde, ao fim dela (D106 item 6).
    assert conn.execute("SELECT COUNT(*) FROM requisicao_log").fetchone()[0] == 1
    saude = conn.execute("SELECT estado, ultimo_tipo, ultimo_ok_em FROM fonte_saude").fetchone()
    assert (saude["estado"], saude["ultimo_tipo"], saude["ultimo_ok_em"]) == (
        "fechado",
        "ok",
        "2026-12-07T12:00:00Z",
    )
    linha = conn.execute("SELECT * FROM verificacao WHERE id = ?", (r1.verificacao_id,)).fetchone()
    assert linha["finalizada_em"] == "2026-12-07T12:00:00Z"
    estat = json.loads(linha["estatisticas_json"])
    assert estat["fontes"]["olx-imoveis"]["outcome"] == "ok"
    assert estat["status_por_fonte"] == {"olx-imoveis": "ok"}
    assert estat["cobertura_completa"] == {"olx-imoveis": True}
    assert obter_monitoramento(conn, mon).ultima_execucao_em == "2026-12-07T12:00:00Z"  # type: ignore[union-attr]

    r2, _ = roda(conn, mon, PAGINA_2, 60)
    assert (r2.status, r2.baseline) == ("ok", False)
    assert (r2.novos, r2.quedas, r2.reaparecidos) == (1, 1, 0)
    eventos = {e["codigo_na_fonte"]: e for e in listar_eventos(conn, mon)}
    assert set(eventos) == {"9000000099", "9000000002"}
    assert eventos["9000000099"]["tipo"] == "novo"
    assert eventos["9000000002"]["tipo"] == "queda_preco"
    assert eventos["9000000002"]["dados"] == {
        "campo": "preco_aluguel",
        "de_cent": 849600,
        "para_cent": 700000,
    }
    # Ainda não houve 3 verificações `ok` completas sem o anúncio ...05: não é sumido (D98).
    assert codigos(conn, mon) == []
    assert codigos(conn, mon, 1) == ["9000000005"]


def test_sumico_so_depois_de_tres_verificacoes_ok(conn: sqlite3.Connection, mon: int) -> None:
    roda(conn, mon, PAGINA_1, 0)
    for minutos in (60, 120):
        roda(conn, mon, PAGINA_2, minutos)
        assert codigos(conn, mon) == []
    r4, _ = roda(conn, mon, PAGINA_2, 180)
    assert (r4.novos, r4.quedas) == (0, 0)
    assert codigos(conn, mon) == ["9000000005"]


def test_fonte_que_falha_grava_falha_e_nao_marca_sumido(conn: sqlite3.Connection, mon: int) -> None:
    roda(conn, mon, PAGINA_1, 0)
    # 404 (``client_error``) não é retentado: a run termina na hora, sem itens.
    resumo, fetcher = roda(conn, mon, None, 60)
    assert fetcher.calls == [URL]
    assert (resumo.status, resumo.itens_validos, resumo.novos) == ("falha", 0, 0)
    assert resumo.status_por_fonte == {"olx-imoveis": "falha"}
    linha = conn.execute(
        "SELECT status, finalizada_em, erro FROM verificacao WHERE id = ?",
        (resumo.verificacao_id,),
    ).fetchone()
    assert linha["status"] == "falha" and linha["finalizada_em"] is not None
    assert "olx-imoveis failed" in linha["erro"]
    m = obter_monitoramento(conn, mon)
    assert m is not None and m.ultima_falha_em == "2026-12-07T13:00:00Z"
    assert (
        conn.execute("SELECT ultima_falha_em FROM fonte_saude").fetchone()["ultima_falha_em"]
        == "2026-12-07T13:00:00Z"
    )
    assert conn.execute("SELECT COUNT(*) FROM requisicao_log WHERE tipo <> 'ok'").fetchone()[0] == 1
    assert codigos(conn, mon, 1) == []  # a verificação `falha` não conta como ausência


def test_fonte_inativa_nao_entra_na_execucao(conn: sqlite3.Connection, mon: int) -> None:
    conn.execute("UPDATE fonte SET ativa = 0")
    fetcher = FakeFetcher({URL: PAGINA_1})
    with pytest.raises(SemFonteAtivaError):
        executar_monitoramento(
            conn, mon, origem="manual", agora=T0, fetcher=fetcher, clock=lambda: T0
        )
    assert fetcher.calls == []
    # D105 item 5: sem fonte ativa nenhuma verificação é gravada.
    assert conn.execute("SELECT COUNT(*) FROM verificacao").fetchone()[0] == 0


def test_parametros_invalidos_sao_recusados_antes_da_rede(
    conn: sqlite3.Connection, mon: int
) -> None:
    # `parametros_json` não validado pelo modelo (gravado por fora, ou de uma versão antiga).
    conn.execute(
        "UPDATE monitoramento SET parametros_json = ? WHERE id = ?",
        (json.dumps({"finalidade": "aluguel", "cidades": [{"uf": "XX", "nome": "X"}]}), mon),
    )
    fetcher = FakeFetcher({URL: PAGINA_1})
    with pytest.raises(ParamsError, match="27 UFs"):
        executar_monitoramento(
            conn, mon, origem="agendada", agora=T0, fetcher=fetcher, clock=lambda: T0
        )
    assert fetcher.calls == []
    linha = conn.execute("SELECT status, finalizada_em, erro FROM verificacao").fetchone()
    assert (linha["status"], linha["finalizada_em"]) == ("falha", "2026-12-07T12:00:00Z")
    assert linha["erro"].startswith("ParamsError")
    assert conn.execute("SELECT COUNT(*) FROM anuncio").fetchone()[0] == 0


def test_fetcher_por_fonte_tem_precedencia(conn: sqlite3.Connection, mon: int) -> None:
    geral, da_fonte = FakeFetcher({}), FakeFetcher({URL: PAGINA_1})
    resumo = executar_monitoramento(
        conn,
        mon,
        origem="manual",
        agora=T0,
        fetcher=geral,
        fetcher_por_fonte={"olx-imoveis": da_fonte},
        clock=lambda: T0,
        vertical=VERTICAL,
    )
    assert (geral.calls, da_fonte.calls) == ([], [URL])
    assert resumo.itens_validos == 5


async def test_versao_assincrona_dentro_de_um_laco(conn: sqlite3.Connection, mon: int) -> None:
    resumo = await executar_monitoramento_async(
        conn,
        mon,
        origem="manual",
        agora=T0,
        fetcher=FakeFetcher({URL: PAGINA_1}),
        clock=lambda: T0,
    )
    assert (resumo.status, resumo.baseline) == ("ok", True)


def test_spec_alterada_depois_da_sincronizacao_e_recusada(
    conn: sqlite3.Connection, mon: int
) -> None:
    conn.execute("UPDATE fonte SET spec_hash = ?", ("0" * 64,))
    with pytest.raises(CatalogoDesatualizadoError, match="mudou depois da sincronização"):
        executar_monitoramento(
            conn, mon, origem="manual", agora=T0, fetcher=FakeFetcher({}), clock=lambda: T0
        )


# ---------------------------------------------------------------- cidade redirecionada (D121)


def test_cidade_que_a_olx_nao_reconhece_deixa_a_execucao_parcial(
    conn: sqlite3.Connection, mon: int
) -> None:
    """D121 item 6: a busca da cidade redirecionada (aqui, a fixture do fallback, com
    ``canonicalUrl`` do Brasil inteiro) é descartada (D90); o erro gravado cita a URL pedida,
    que traz a cidade; a verificação é parcial e não conta para o sumiço (D35, D98)."""
    outra = "https://www.olx.com.br/imoveis/aluguel/estado-mg/paraisopolis"
    params = valida_params(
        ParamsImoveis,
        {"finalidade": "aluguel", "cidades": [*SANTOS, {"uf": "MG", "nome": "Paraisópolis"}]},
    )
    conn.execute(
        "UPDATE monitoramento SET parametros_json = ? WHERE id = ?", (json.dumps(params), mon)
    )
    fallback = (FIXTURES / "fallback_slug_inexistente" / "page.html").read_bytes()
    fallback += b"<!-- enchimento de teste -->" + b"." * max(0, MIN_BYTES - len(fallback))
    roda(conn, mon, PAGINA_1, 0)  # baseline: só Santos
    for minutos in (60, 120, 180):
        fetcher = FakeFetcher({URL: PAGINA_2, outra: fallback})
        resumo = executar_monitoramento(
            conn,
            mon,
            origem="manual",
            agora=em(minutos),
            fetcher=fetcher,
            clock=partial(em, minutos),
            relogio=RelogioFalso(em(minutos)),
        )
        assert fetcher.calls == [URL, outra]
        assert resumo.status_por_fonte == {"olx-imoveis": "parcial"}
        erro = conn.execute(
            "SELECT erro FROM verificacao WHERE id = ?", (resumo.verificacao_id,)
        ).fetchone()["erro"]
        assert f"{outra}: " in erro
    # três verificações sem o ...05, mas nenhuma completa: nada é sumido (D35)
    assert codigos(conn, mon) == []
