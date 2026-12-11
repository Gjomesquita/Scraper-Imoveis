"""Executor e catálogo do motor com uma vertical de brinquedo montada em ``tmp_path``.

Não importa nenhuma vertical real (``platform`` não pode, D55): o ``VerticalRegistrada`` é
construído aqui, com um ``vertical.yaml`` e duas specs mínimas. O caminho feliz com itens de
imóveis (e a OLX) fica em ``tests/test_plataforma_executa_olx.py``, na raiz.

**Sem rede.** Cada fonte recebe um ``FakeFetcher``; a criação de uma sessão HTTP real
(``curl_cffi``) é barrada, como em ``engine/tests/conftest.py``.
"""

from __future__ import annotations

import hashlib
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

import pytest
from pydantic import BaseModel, ConfigDict
from scraper_engine import FakeFetcher, ParamsError, VerticalError, VerticalRegistrada
from scraper_platform.catalogo_motor import (
    hash_arquivo,
    hash_conteudo,
    sincronizar_catalogo_da_vertical,
)
from scraper_platform.executor import (
    CatalogoDesatualizadoError,
    SemFonteAtivaError,
    encerrar_verificacoes_orfas,
    executar_monitoramento,
)
from scraper_platform.store import (
    FonteCatalogo,
    NovoMonitoramento,
    VerticalCatalogo,
    criar_monitoramento,
    definir_fonte_ativa,
    definir_fontes,
    fontes_do_monitoramento,
    iniciar_verificacao,
    sincronizar_catalogo,
)

T0 = datetime(2026, 12, 7, 12, 0, 0, tzinfo=UTC)

VERTICAL_YAML = """\
vertical: livros
versao: 3
campos:
  titulo: { tipo: str, nulo: false }
atributos:
  tipo_imovel: { tipo: enum, nulo: true, valores: [casa, outro] }
"""

SPEC = """\
source: {slug}
name: {nome}
base_url: https://{host}/livros
vertical: livros
robots_policy: ignore
last_verified: 2026-12-05
search:
  path: ["{{genero}}"]
extract:
  type: rsc_json
  items_key: books
  require: [bookId]
  total_key: totalBooks
fields:
  codigo_na_fonte: {{ path: bookId, parse: [str] }}
  titulo: {{ path: title }}
"""


class ParamsLivros(BaseModel):
    model_config = ConfigDict(extra="forbid")

    genero: Literal["ficcao", "tecnico"]


@pytest.fixture(autouse=True)
def _sem_rede(monkeypatch: pytest.MonkeyPatch) -> None:
    def recusa(*_: object, **__: object) -> None:
        raise AssertionError("teste tentou criar uma sessão HTTP real (curl_cffi)")

    monkeypatch.setattr("scraper_engine.fetch.curl._SessaoCurl.__init__", recusa)


@pytest.fixture
def pasta(tmp_path: Path) -> Path:
    specs = tmp_path / "specs"
    specs.mkdir()
    (tmp_path / "livros.vertical.yaml").write_text(VERTICAL_YAML, encoding="utf-8")
    for slug, nome, host in (("loja-a", "Loja A", "a.example"), ("loja-b", "Loja B", "b.example")):
        texto = SPEC.format(slug=slug, nome=nome, host=host)
        (specs / f"{slug}.yaml").write_text(texto, encoding="utf-8")
    return tmp_path


@pytest.fixture
def registro(pasta: Path) -> VerticalRegistrada:
    return VerticalRegistrada(
        vertical_yaml=pasta / "livros.vertical.yaml",
        modelo_params=ParamsLivros,
        nome="Livros",
        pasta_specs=pasta / "specs",
        fontes=("loja-a.yaml", "loja-b.yaml"),
    )


@pytest.fixture
def mon(conn: sqlite3.Connection, registro: VerticalRegistrada) -> int:
    sincronizar_catalogo_da_vertical(conn, "livros", agora=T0, vertical=registro)
    return criar_monitoramento(
        conn,
        NovoMonitoramento(
            vertical_slug="livros",
            titulo="Ficção",
            frequencia_min=60,
            parametros={"genero": "ficcao"},
        ),
        agora=T0,
    )


def _pagina(*ids: int) -> str:
    livros = ",".join(f'{{\\"bookId\\":{i},\\"title\\":\\"Livro {i}\\"}}' for i in ids)
    return (
        '<html><body><script>self.__next_f.push([1,"{\\"page\\":{\\"totalBooks\\":'
        f'{len(ids)},\\"books\\":[{livros}]}}}}"])</script></body></html>'
    )


def test_catalogo_vem_dos_arquivos_da_vertical(
    conn: sqlite3.Connection, pasta: Path, registro: VerticalRegistrada
) -> None:
    r = sincronizar_catalogo_da_vertical(conn, "livros", agora=T0, vertical=registro)
    assert sorted(r.fonte_ids) == ["loja-a", "loja-b"]
    assert (r.vertical_alterada, sorted(r.fontes_alteradas)) == (True, ["loja-a", "loja-b"])
    vt = conn.execute("SELECT * FROM vertical").fetchone()
    assert (vt["slug"], vt["nome"], vt["schema_versao"]) == ("livros", "Livros", 3)
    # D105 item 1: hash do texto com LF, mesmo que o arquivo em disco tenha CRLF (Windows).
    assert vt["schema_hash"] == hashlib.sha256(VERTICAL_YAML.encode()).hexdigest()
    a = conn.execute(
        "SELECT f.*, d.host FROM fonte f JOIN dominio d ON d.id = f.dominio_id"
        " WHERE f.slug = 'loja-a'"
    ).fetchone()
    assert (a["nome"], a["host"], a["url_base"]) == (
        "Loja A",
        "a.example",
        "https://a.example/livros",
    )
    assert (a["spec_arquivo"], a["robots_policy"], a["spec_verificada_em"]) == (
        "loja-a.yaml",
        "ignore",
        "2026-12-05",
    )
    spec_a = SPEC.format(slug="loja-a", nome="Loja A", host="a.example")
    assert a["spec_hash"] == hashlib.sha256(spec_a.encode()).hexdigest()
    assert [t["slug"] for t in conn.execute("SELECT slug FROM tipo_imovel ORDER BY slug")] == [
        "apartamento",
        "casa",
        "comercial",
        "outro",
        "terreno",
    ]  # os da migração; o enum do schema só faz upsert por slug

    # Mudar o YAML de uma fonte muda só o hash dela.
    (pasta / "specs" / "loja-b.yaml").write_text(
        SPEC.format(slug="loja-b", nome="Loja B", host="b.example") + "# editada\n",
        encoding="utf-8",
    )
    r2 = sincronizar_catalogo_da_vertical(conn, "livros", agora=T0, vertical=registro)
    assert (r2.fontes_alteradas, r2.vertical_alterada) == (["loja-b"], False)


def test_vertical_sem_pasta_de_specs_ou_com_nome_diferente_e_recusada(
    conn: sqlite3.Connection, pasta: Path, registro: VerticalRegistrada
) -> None:
    sem_pasta = VerticalRegistrada(vertical_yaml=pasta / "livros.vertical.yaml")
    with pytest.raises(VerticalError, match="pasta_specs"):
        sincronizar_catalogo_da_vertical(conn, "livros", agora=T0, vertical=sem_pasta)
    with pytest.raises(VerticalError, match="declara 'livros'"):
        sincronizar_catalogo_da_vertical(conn, "outra", agora=T0, vertical=registro)


def test_so_a_fonte_ativa_roda_e_a_inativa_fica_de_fora(
    conn: sqlite3.Connection, mon: int, registro: VerticalRegistrada
) -> None:
    conn.execute("UPDATE fonte SET ativa = 0 WHERE slug = 'loja-b'")
    a = FakeFetcher({"https://a.example/livros/ficcao": _pagina(1, 2)})
    b = FakeFetcher({})
    resumo = executar_monitoramento(
        conn,
        mon,
        origem="manual",
        agora=T0,
        fetcher_por_fonte={"loja-a": a, "loja-b": b},
        vertical=registro,
        clock=lambda: T0,
    )
    assert (a.calls, b.calls) == (["https://a.example/livros/ficcao"], [])
    assert list(resumo.status_por_fonte) == ["loja-a"]
    assert (resumo.paginas, resumo.itens_brutos) == (1, 2)
    # Itens fora do formato de imóveis: contados como inválidos, sem derrubar a verificação.
    assert (resumo.status, resumo.baseline, resumo.itens_invalidos) == ("ok", True, 2)


def test_monitoramento_com_fontes_escolhidas_ignora_as_outras(
    conn: sqlite3.Connection, mon: int, registro: VerticalRegistrada
) -> None:
    definir_fontes(conn, mon, ["loja-b"], agora=T0)
    assert fontes_do_monitoramento(conn, mon) == ["loja-b"]
    a, b = FakeFetcher({}), FakeFetcher({"https://b.example/livros/ficcao": _pagina(7)})
    resumo = executar_monitoramento(
        conn,
        mon,
        origem="manual",
        agora=T0,
        fetcher_por_fonte={"loja-a": a, "loja-b": b},
        vertical=registro,
        clock=lambda: T0,
    )
    assert (a.calls, list(resumo.status_por_fonte)) == ([], ["loja-b"])


def test_fonte_inativa_escolhida_explicitamente_tambem_nao_roda(
    conn: sqlite3.Connection, mon: int, registro: VerticalRegistrada
) -> None:
    definir_fontes(conn, mon, ["loja-a"], agora=T0)
    conn.execute("UPDATE fonte SET ativa = 0 WHERE slug = 'loja-a'")
    with pytest.raises(SemFonteAtivaError):
        executar_monitoramento(
            conn, mon, origem="manual", agora=T0, fetcher=FakeFetcher({}), vertical=registro
        )
    # D105 item 5: a checagem vem antes de `iniciar_verificacao`; nada é gravado.
    assert conn.execute("SELECT COUNT(*) FROM verificacao").fetchone()[0] == 0
    ultima = conn.execute("SELECT ultima_execucao_em, ultima_falha_em FROM monitoramento")
    assert tuple(ultima.fetchone()) == (None, None)


def test_sem_fonte_ativa_o_agendador_nao_enche_o_banco_de_verificacoes(
    conn: sqlite3.Connection, mon: int, registro: VerticalRegistrada
) -> None:
    for slug in ("loja-a", "loja-b"):
        assert definir_fonte_ativa(conn, slug, False, agora=T0) is True
    for _ in range(3):
        with pytest.raises(SemFonteAtivaError):
            executar_monitoramento(
                conn, mon, origem="agendada", agora=T0, fetcher=FakeFetcher({}), vertical=registro
            )
    assert conn.execute("SELECT COUNT(*) FROM verificacao").fetchone()[0] == 0


def test_sincronizacao_nunca_muda_ativa_e_ativar_e_operacao_do_store(
    conn: sqlite3.Connection, registro: VerticalRegistrada
) -> None:
    """D105 item 2: fonte nova nasce ativa; a sincronização não liga nem desliga nada."""
    sincronizar_catalogo_da_vertical(conn, "livros", agora=T0, vertical=registro)
    ativa = "SELECT slug, ativa FROM fonte ORDER BY slug"
    assert [tuple(r) for r in conn.execute(ativa)] == [("loja-a", 1), ("loja-b", 1)]

    assert definir_fonte_ativa(conn, "loja-b", False, agora=T0) is True
    assert definir_fonte_ativa(conn, "loja-b", False, agora=T0) is False  # já estava
    sincronizar_catalogo_da_vertical(conn, "livros", agora=T0, vertical=registro)
    assert [tuple(r) for r in conn.execute(ativa)] == [("loja-a", 1), ("loja-b", 0)]

    # Mesmo com a spec mudada (fonte alterada), a sincronização preserva o `ativa`.
    caminho = registro.pasta_specs / "loja-b.yaml"  # type: ignore[operator]
    caminho.write_text(caminho.read_text(encoding="utf-8") + "# editada\n", encoding="utf-8")
    r = sincronizar_catalogo_da_vertical(conn, "livros", agora=T0, vertical=registro)
    assert r.fontes_alteradas == ["loja-b"]
    assert [tuple(r) for r in conn.execute(ativa)] == [("loja-a", 1), ("loja-b", 0)]

    # O store sincronizado direto também não toca em `ativa`.
    linha = conn.execute("SELECT * FROM fonte WHERE slug = 'loja-b'").fetchone()
    sincronizar_catalogo(
        conn,
        VerticalCatalogo(
            "livros", "Livros", 3, conn.execute("SELECT schema_hash FROM vertical").fetchone()[0]
        ),
        [
            FonteCatalogo(
                linha["slug"],
                linha["nome"],
                "b.example",
                linha["url_base"],
                linha["spec_arquivo"],
                linha["spec_hash"],
            )
        ],
        agora=T0,
    )
    assert [tuple(r) for r in conn.execute(ativa)] == [("loja-a", 1), ("loja-b", 0)]

    assert definir_fonte_ativa(conn, "loja-b", True, agora=T0) is True
    assert [tuple(r) for r in conn.execute(ativa)] == [("loja-a", 1), ("loja-b", 1)]
    with pytest.raises(LookupError):
        definir_fonte_ativa(conn, "inexistente", True, agora=T0)


def test_hash_igual_com_crlf_e_lf(
    conn: sqlite3.Connection, pasta: Path, registro: VerticalRegistrada
) -> None:
    """D105 item 1: checkout no Windows (CRLF) e no Linux (LF) dão o mesmo hash."""
    lf, crlf = b"a: 1\nb: 2\n", b"a: 1\r\nb: 2\r\n"
    assert hash_conteudo(lf) == hash_conteudo(crlf) == hashlib.sha256(lf).hexdigest()
    assert hash_conteudo(b"a\rb") != hash_conteudo(b"a\nb")  # só CRLF é normalizado

    caminhos = [pasta / "livros.vertical.yaml", pasta / "specs" / "loja-a.yaml"]
    for caminho in caminhos:
        caminho.write_bytes(caminho.read_bytes().replace(b"\r\n", b"\n"))
    sincronizar_catalogo_da_vertical(conn, "livros", agora=T0, vertical=registro)
    consulta = (
        "SELECT f.spec_hash, vt.schema_hash FROM fonte f JOIN vertical vt"
        " ON vt.id = f.vertical_id WHERE f.slug = 'loja-a'"
    )
    antes = tuple(conn.execute(consulta).fetchone())
    for caminho in caminhos:
        caminho.write_bytes(caminho.read_bytes().replace(b"\n", b"\r\n"))
    assert b"\r\n" in caminhos[0].read_bytes()
    r = sincronizar_catalogo_da_vertical(conn, "livros", agora=T0, vertical=registro)
    assert (r.fontes_alteradas, r.vertical_alterada) == ([], False)
    assert tuple(conn.execute(consulta).fetchone()) == antes
    assert hash_arquivo(caminhos[1]) == antes[0]


def test_falha_de_uma_fonte_rebaixa_a_verificacao_sem_perder_a_outra(
    conn: sqlite3.Connection, mon: int, registro: VerticalRegistrada
) -> None:
    resumo = executar_monitoramento(
        conn,
        mon,
        origem="agendada",
        agora=T0,
        fetcher_por_fonte={
            "loja-a": FakeFetcher({"https://a.example/livros/ficcao": _pagina(1)}),
            "loja-b": FakeFetcher({}),  # 404
        },
        vertical=registro,
        clock=lambda: T0,
    )
    assert resumo.status_por_fonte == {"loja-a": "ok", "loja-b": "falha"}
    assert resumo.status == "falha"  # o pior entre as fontes (D97)


def test_parametros_invalidos_fecham_a_verificacao_como_falha_e_relancam(
    conn: sqlite3.Connection, mon: int, registro: VerticalRegistrada
) -> None:
    conn.execute('UPDATE monitoramento SET parametros_json = \'{"genero": "poesia"}\'')
    fetcher = FakeFetcher({})
    with pytest.raises(ParamsError):
        executar_monitoramento(
            conn, mon, origem="manual", agora=T0, fetcher=fetcher, vertical=registro
        )
    assert fetcher.calls == []
    linha = conn.execute("SELECT status, finalizada_em, erro FROM verificacao").fetchone()
    assert linha["status"] == "falha" and linha["finalizada_em"] is not None
    assert linha["erro"].startswith("ParamsError")


def test_hash_do_catalogo_desatualizado_e_recusado(
    conn: sqlite3.Connection, mon: int, pasta: Path, registro: VerticalRegistrada
) -> None:
    (pasta / "livros.vertical.yaml").write_text(VERTICAL_YAML + "# editado\n", encoding="utf-8")
    with pytest.raises(CatalogoDesatualizadoError, match="vertical.yaml"):
        executar_monitoramento(
            conn, mon, origem="manual", agora=T0, fetcher=FakeFetcher({}), vertical=registro
        )
    sincronizar_catalogo_da_vertical(conn, "livros", agora=T0, vertical=registro)
    (pasta / "specs" / "loja-a.yaml").write_text(
        SPEC.format(slug="loja-a", nome="Loja A", host="a.example") + "# editada\n",
        encoding="utf-8",
    )
    with pytest.raises(CatalogoDesatualizadoError, match="loja-a.yaml"):
        executar_monitoramento(
            conn, mon, origem="manual", agora=T0, fetcher=FakeFetcher({}), vertical=registro
        )


def test_monitoramento_inexistente_nao_cria_verificacao(
    conn: sqlite3.Connection, mon: int, registro: VerticalRegistrada
) -> None:
    with pytest.raises(LookupError):
        executar_monitoramento(conn, 999, origem="manual", agora=T0, vertical=registro)
    assert conn.execute("SELECT COUNT(*) FROM verificacao").fetchone()[0] == 0


def test_verificacoes_orfas_sao_encerradas_na_subida(conn: sqlite3.Connection, mon: int) -> None:
    vid = iniciar_verificacao(conn, mon, origem="agendada", agora=T0)
    assert encerrar_verificacoes_orfas(conn, agora=T0) == 1
    linha = conn.execute("SELECT status, finalizada_em FROM verificacao WHERE id = ?", (vid,))
    assert tuple(linha.fetchone()) == ("falha", "2026-12-07T12:00:00Z")
