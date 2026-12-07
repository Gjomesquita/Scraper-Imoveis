"""ArquivoFetcher (D57) e o desfecho da run (D56) com páginas locais."""

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from scraper_engine import ArquivoFetcher, FakeFetcher, Pipeline, RunResult, load_spec
from scraper_engine.fetch import caminho_de_url

TOY = Path(__file__).parent / "fixtures" / "toy"


def relogio() -> datetime:
    return datetime(2026, 12, 6, 12, 0, 0, tzinfo=UTC)


def html_rsc(payload: Any) -> str:
    return f"<script>self.__next_f.push([1,{json.dumps(json.dumps(payload))}])</script>"


async def test_le_arquivo_local_com_status_200() -> None:
    url = (TOY / "pagina_1.html").as_uri()
    resp = await ArquivoFetcher().fetch(url)
    assert resp.status == 200
    assert resp.body == (TOY / "pagina_1.html").read_bytes()
    assert resp.url == url


async def test_arquivo_ausente_vira_404(tmp_path: Path) -> None:
    f = ArquivoFetcher()
    resp = await f.fetch((tmp_path / "nao_existe.html").as_uri())
    assert (resp.status, resp.body) == (404, b"")
    assert len(f.calls) == 1


async def test_diretorio_nao_e_pagina(tmp_path: Path) -> None:
    try:
        resp = await ArquivoFetcher().fetch(tmp_path.as_uri())
    except PermissionError:  # Windows recusa ler diretório com PermissionError
        return
    assert resp.status == 404


@pytest.mark.parametrize("url", ["https://x.example/a", "http://x.example/a", "pasta/a.html"])
async def test_recusa_url_que_nao_e_file(url: str) -> None:
    with pytest.raises(ValueError, match="file://"):
        await ArquivoFetcher().fetch(url)


def test_caminho_de_url_ida_e_volta(tmp_path: Path) -> None:
    alvo = tmp_path / "com espaço" / "página.html"
    assert caminho_de_url(alvo.as_uri()) == alvo
    assert caminho_de_url(alvo.as_uri().replace("file://", "file://localhost", 1)) == alvo


# ---------------------------------------------------------------- desfecho (D56)


def _pipeline(fetcher: FakeFetcher) -> Pipeline:
    return Pipeline(load_spec(TOY / "livros.yaml"), fetcher, relogio)


VAZIA_VERIFICADA = html_rsc({"page": {"totalBooks": 0, "perPage": 2, "books": []}})
VAZIA_COM_TOTAL = html_rsc({"page": {"totalBooks": 7, "perPage": 2, "books": []}})
VAZIA_SEM_TOTAL = html_rsc({"page": {"books": []}})


@pytest.mark.parametrize(
    ("respostas", "statuses", "urls", "esperado"),
    [
        ({"a": TOY / "pagina_1.html"}, {}, ["a"], "ok"),
        ({"a": VAZIA_VERIFICADA}, {}, ["a"], "ok_empty_verified"),
        ({"a": TOY / "pagina_1.html"}, {}, ["a", "ausente"], "partial"),
        ({"a": TOY / "pagina_1.html", "b": "<html></html>"}, {}, ["a", "b"], "partial"),
        ({"a": "x"}, {"a": 403}, ["a"], "failed"),  # bloqueio nunca vira lista vazia ok
        ({}, {}, ["ausente"], "failed"),
        ({"a": "<html></html>"}, {}, ["a"], "failed"),  # payload ausente
        ({"a": VAZIA_COM_TOTAL}, {}, ["a"], "failed"),  # vazio com total > 0
        ({"a": VAZIA_SEM_TOTAL}, {}, ["a"], "failed"),  # vazio sem total legível
        ({"a": VAZIA_VERIFICADA}, {}, ["a", "ausente"], "failed"),  # zero itens e erro
        ({}, {}, [], "failed"),  # nenhuma URL
    ],
)
async def test_outcome(
    respostas: dict[str, str | Path],
    statuses: dict[str, int],
    urls: list[str],
    esperado: str,
) -> None:
    res = await _pipeline(FakeFetcher(respostas, statuses=statuses)).run(urls)
    assert res.outcome == esperado


def test_outcome_conta_erro_de_pos_processador_como_parcial() -> None:
    res = RunResult(itens=[{"a": 1}], erros=["u: pós-processador f: KeyError: 'x'"])
    assert res.outcome == "partial"
