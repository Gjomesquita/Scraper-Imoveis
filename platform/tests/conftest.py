"""Fixtures da plataforma: banco migrado em arquivo temporário, catálogo e fábricas de itens.

Os itens seguem o formato da D51/D52. As fábricas ficam como fixtures (e não em módulo
auxiliar) porque o pytest roda com ``--import-mode=importlib``.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Iterator, Mapping, Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from scraper_engine import VerticalRegistrada
from scraper_platform.catalogo_motor import sincronizar_catalogo_da_vertical
from scraper_platform.db import abrir, migrar
from scraper_platform.store import (
    FonteCatalogo,
    NovoMonitoramento,
    ResultadoFonte,
    ResumoVerificacao,
    TipoImovelCatalogo,
    VerticalCatalogo,
    criar_monitoramento,
    registrar_verificacao,
    sincronizar_catalogo,
)
from scraper_platform.tempo import iso_z

T0 = datetime(2026, 12, 7, 12, 0, 0, tzinfo=UTC)
HASH_A = "a" * 64
HASH_B = "b" * 64
HASH_SPEC = "c" * 64
HASH_SPEC2 = "d" * 64

Rodar = Callable[..., ResumoVerificacao]
FabricaItem = Callable[..., dict[str, Any]]


def em(minutos: int) -> datetime:
    """Instante ``minutos`` depois de ``T0``."""
    return T0 + timedelta(minutes=minutos)


@pytest.fixture
def caminho_banco(tmp_path: Path) -> Path:
    return tmp_path / "produto.db"


@pytest.fixture
def conn(caminho_banco: Path) -> Iterator[sqlite3.Connection]:
    c = abrir(caminho_banco)
    migrar(c, agora=T0)
    yield c
    c.close()


@pytest.fixture
def catalogo(conn: sqlite3.Connection) -> dict[str, int]:
    """Vertical ``imoveis`` e duas fontes; devolve ``{slug: id}`` das fontes."""
    r = sincronizar_catalogo(
        conn,
        VerticalCatalogo("imoveis", "Imóveis", 1, HASH_A),
        [
            FonteCatalogo(
                "olx-imoveis",
                "OLX Imóveis",
                "www.olx.com.br",
                "https://www.olx.com.br",
                "olx-imoveis.yaml",
                HASH_SPEC,
            ),
            FonteCatalogo(
                "outra-fonte",
                "Outra fonte",
                "www.outra.com.br",
                "https://www.outra.com.br",
                "outra-fonte.yaml",
                HASH_SPEC,
            ),
        ],
        [TipoImovelCatalogo("apartamento", "Apartamento")],
        agora=T0,
    )
    return r.fonte_ids


@pytest.fixture
def mon(conn: sqlite3.Connection, catalogo: dict[str, int]) -> int:
    """Monitoramento com as fontes da vertical (sem linhas em ``monitoramento_fonte``)."""
    return criar_monitoramento(
        conn,
        NovoMonitoramento(
            vertical_slug="imoveis",
            titulo="Aluguel em Santos",
            frequencia_min=60,
            parametros={
                "finalidade": "aluguel",
                "cidades": [{"uf": "SP", "nome": "Santos"}],
                "quartos_min": None,
            },
        ),
        agora=T0,
    )


@pytest.fixture
def mon2(conn: sqlite3.Connection, catalogo: dict[str, int]) -> int:
    return criar_monitoramento(
        conn,
        NovoMonitoramento(
            vertical_slug="imoveis",
            titulo="Venda em Santos",
            frequencia_min=60,
            parametros={"finalidade": "venda", "cidades": [{"uf": "SP", "nome": "Santos"}]},
        ),
        agora=T0,
    )


@pytest.fixture
def item() -> FabricaItem:
    """Fábrica de item de aluguel completo; ``atributos`` e demais campos podem ser trocados.

    Sem ``coletado_em``: ``rodar`` o preenche com o instante da verificação.
    """

    def fabrica(codigo: str = "1", **campos: Any) -> dict[str, Any]:
        atributos = {
            "tipo_imovel": "apartamento",
            "tipo_imovel_bruto": "Aluguel - apartamento padrão",
            "condominio_cent": 50000,
            "iptu_cent": 10000,
            "area_m2": 80.0,
            "quartos": 2,
            "banheiros": 1,
            "vagas": 1,
            "renovado_ha_s": 0,
            "categoria_id": "1002",
        }
        atributos.update(campos.pop("atributos", {}))
        base: dict[str, Any] = {
            "fonte": "olx-imoveis",
            "vertical": "imoveis",
            "codigo_na_fonte": codigo,
            "link": f"https://sp.fixture.invalid/imoveis/{codigo}",
            "titulo": f"Apartamento {codigo}",
            "preco_anterior_fonte_cent": None,
            "imagem": f"https://img.fixture.invalid/{codigo}.jpg",
            "localizacao_texto": "Santos, Boqueirão",
            "cidade": "Santos",
            "bairro": "Boqueirão",
            "uf": "SP",
            "anunciado_em": "2026-12-04T01:44:53Z",
            "profissional": True,
            "destaque_fonte": False,
            "destaque_imobiliario": False,
            "fixado_topo": False,
            "finalidade": "aluguel",
            "preco_venda_cent": None,
            "preco_aluguel_cent": 300000,
            "total_mensal_cent": 360000,
            "atributos": atributos,
        }
        base.update(campos)
        return base

    return fabrica


@pytest.fixture
def rodar(conn: sqlite3.Connection, mon: int) -> Rodar:
    """Registra uma verificação de uma fonte no instante ``em(minutos)``.

    ``itens`` recebem ``coletado_em`` desse instante (se não trouxerem o seu).
    """

    def executa(
        itens: Sequence[Mapping[str, Any]] = (),
        *,
        minutos: int,
        outcome: str | None = None,
        stop_reason: str = "completed",
        fonte: str = "olx-imoveis",
        monitoramento: int | None = None,
        origem: str = "agendada",
        estatisticas: Mapping[str, Any] | None = None,
        requisicoes: Sequence[Mapping[str, Any]] = (),
        resultados: Sequence[ResultadoFonte] | None = None,
    ) -> ResumoVerificacao:
        momento = em(minutos)
        if resultados is None:
            lista = []
            for it in itens:
                novo = dict(it)
                novo.setdefault("coletado_em", iso_z(momento))
                lista.append(novo)
            desfecho = outcome or ("ok" if lista else "ok_empty_verified")
            resultados = [
                ResultadoFonte(
                    fonte,
                    desfecho,
                    stop_reason,
                    estatisticas or {"n_paginas": 1, "itens_brutos": len(lista)},
                    lista,
                    requisicoes,
                )
            ]
        return registrar_verificacao(
            conn,
            monitoramento if monitoramento is not None else mon,
            resultados,
            origem=origem,
            agora=momento,
        )

    return executa


# ---------------------------------------------------------------- vertical de brinquedo (S7)
# Igual à de ``test_platform_executor.py``: duas fontes em domínios diferentes, sem rede.

LIVROS_YAML = """\
vertical: livros
versao: 1
campos:
  titulo: { tipo: str, nulo: false }
"""

LIVROS_SPEC = """\
source: {slug}
name: {slug}
base_url: https://{host}/livros
vertical: livros
robots_policy: ignore
last_verified: 2026-12-05
search:
  path: ["ficcao"]
extract:
  type: rsc_json
  items_key: books
  require: [bookId]
  total_key: totalBooks
fields:
  codigo_na_fonte: {{ path: bookId, parse: [str] }}
  titulo: {{ path: title }}
"""


@pytest.fixture(autouse=True)
def _sem_rede_curl(monkeypatch: pytest.MonkeyPatch) -> None:
    """Salvaguarda do ``engine/tests/conftest.py``: nenhuma sessão HTTP real."""

    def recusa(*_: object, **__: object) -> None:
        raise AssertionError("teste tentou criar uma sessão HTTP real (curl_cffi)")

    monkeypatch.setattr("scraper_engine.fetch.curl._SessaoCurl.__init__", recusa)


@pytest.fixture
def livros(tmp_path: Path) -> VerticalRegistrada:
    pasta = tmp_path / "livros"
    (pasta / "specs").mkdir(parents=True)
    (pasta / "vertical.yaml").write_text(LIVROS_YAML, encoding="utf-8")
    for slug, host in (("loja-a", "a.example"), ("loja-b", "b.example")):
        (pasta / "specs" / f"{slug}.yaml").write_text(
            LIVROS_SPEC.format(slug=slug, host=host), encoding="utf-8"
        )
    return VerticalRegistrada(
        vertical_yaml=pasta / "vertical.yaml",
        nome="Livros",
        pasta_specs=pasta / "specs",
        fontes=("loja-a.yaml", "loja-b.yaml"),
    )


@pytest.fixture
def novo_livros(conn: sqlite3.Connection, livros: VerticalRegistrada) -> Callable[..., int]:
    """Fábrica de monitoramento da vertical de brinquedo (catálogo sincronizado uma vez)."""
    sincronizar_catalogo_da_vertical(conn, "livros", agora=T0, vertical=livros)

    def fabrica(
        fontes: Sequence[str] = ("loja-a",),
        *,
        frequencia_min: int = 60,
        hora_diario_min: int | None = None,
        criado_em: datetime = T0,
    ) -> int:
        return criar_monitoramento(
            conn,
            NovoMonitoramento(
                vertical_slug="livros",
                titulo="Ficção",
                frequencia_min=frequencia_min,
                hora_diario_min=hora_diario_min,
                parametros={},
                fontes=fontes,
            ),
            agora=criado_em,
        )

    return fabrica
