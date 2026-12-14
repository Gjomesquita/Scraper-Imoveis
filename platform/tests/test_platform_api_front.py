"""Front compilado servido pela API na mesma origem (S11, D125 item 1).

Herméticos: uma pasta temporária faz o papel do ``web/dist``; a API recebe a conexão do banco
temporário, sem agendador.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Iterator, Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from scraper_platform import cli
from scraper_platform.api import Recursos, create_app
from scraper_platform.api.front import caminhos_do_front
from scraper_platform.config import Config, ConfigError
from scraper_platform.db import abrir, migrar

T0 = datetime(2026, 12, 14, 12, 0, 0, tzinfo=UTC)
TOKEN = "f" * 40
AUTH = {"Authorization": f"Bearer {TOKEN}"}
INDEX = "<!doctype html><html><body><div id='root'></div></body></html>"
#: Arquivos que o ``vite build`` do ``web/`` produz (amostra), com o conteúdo.
ARQUIVOS = {
    "index.html": INDEX,
    "config.json": '{ "apiUrl": "" }',
    "sw.js": "self.addEventListener('push', () => {});",
    "registerSW.js": "navigator.serviceWorker.register('/sw.js');",
    "manifest.webmanifest": '{"name": "Imóveis"}',
    "pwa-192x192.png": "png",
    "assets/index-abc123.js": "console.log(1);",
    "assets/index-abc123.css": "body{}",
}


@pytest.fixture
def pasta_web(tmp_path: Path) -> Path:
    pasta = tmp_path / "dist"
    for nome, conteudo in ARQUIVOS.items():
        arquivo = pasta / nome
        arquivo.parent.mkdir(parents=True, exist_ok=True)
        arquivo.write_text(conteudo, encoding="utf-8")
    return pasta


Fabrica = Callable[..., TestClient]


@pytest.fixture
def cliente(conn: sqlite3.Connection, caminho_banco: Path) -> Iterator[Fabrica]:
    """``TestClient`` sem token; ``web_dir`` e os demais campos vão para a ``Config``."""
    abertos: list[TestClient] = []

    def fabrica(**config: Any) -> TestClient:
        config = {"api_token": TOKEN, **config}
        app = create_app(Config(db_path=caminho_banco, **config), recursos=Recursos(conn))
        c = TestClient(app)
        c.__enter__()
        abertos.append(c)
        return c

    yield fabrica
    for c in abertos:
        c.__exit__(None, None, None)


@pytest.mark.parametrize("caminho", ["/", "/index.html"])
def test_pagina_do_app_aberta_sem_token(cliente: Fabrica, pasta_web: Path, caminho: str) -> None:
    r = cliente(web_dir=pasta_web).get(caminho)
    assert r.status_code == 200
    assert r.text == INDEX
    assert r.headers["content-type"].startswith("text/html")
    assert r.headers["cache-control"] == "no-cache"


@pytest.mark.parametrize("nome", sorted(ARQUIVOS))
def test_arquivos_do_front_abertos_sem_token(cliente: Fabrica, pasta_web: Path, nome: str) -> None:
    r = cliente(web_dir=pasta_web).get(f"/{nome}")
    assert r.status_code == 200
    assert r.text == ARQUIVOS[nome]


def test_config_json_e_sw_sem_cache_e_assets_com_cache_padrao(
    cliente: Fabrica, pasta_web: Path
) -> None:
    c = cliente(web_dir=pasta_web)
    for caminho in ("/config.json", "/sw.js", "/manifest.webmanifest", "/registerSW.js"):
        assert c.get(caminho).headers["cache-control"] == "no-cache", caminho
    assert "cache-control" not in c.get("/assets/index-abc123.js").headers


def test_head_de_arquivo_do_front(cliente: Fabrica, pasta_web: Path) -> None:
    assert cliente(web_dir=pasta_web).head("/config.json").status_code == 200


def test_rotas_da_api_continuam_protegidas_com_o_front(cliente: Fabrica, pasta_web: Path) -> None:
    c = cliente(web_dir=pasta_web)
    for caminho in ("/monitoramentos", "/verticais", "/openapi.json", "/push/chave"):
        r = c.get(caminho)
        assert r.status_code == 401, caminho
        assert r.headers["www-authenticate"] == "Bearer"
    assert c.get("/monitoramentos", headers=AUTH).status_code == 200
    assert c.get("/openapi.json", headers=AUTH).status_code == 200
    assert c.get("/health").status_code == 200


def test_caminho_fora_do_front_pede_token_e_nao_cai_no_index(
    cliente: Fabrica, pasta_web: Path
) -> None:
    c = cliente(web_dir=pasta_web)
    for caminho in ("/nada", "/assets/nada.js", "/monitoramentos/1/ofertas/x/y", "/assets"):
        assert c.get(caminho).status_code == 401, caminho
    r = c.get("/nada", headers=AUTH)
    assert r.status_code == 404
    assert INDEX not in r.text


def test_metodo_que_nao_e_get_em_arquivo_do_front(cliente: Fabrica, pasta_web: Path) -> None:
    # Aberto para leitura; escrita não existe (405 do StaticFiles).
    assert cliente(web_dir=pasta_web).post("/config.json").status_code == 405


def test_sem_a_variavel_nenhum_arquivo_e_servido(cliente: Fabrica) -> None:
    c = cliente()
    assert c.get("/").status_code == 401
    assert c.get("/config.json").status_code == 401
    assert c.get("/", headers=AUTH).status_code == 404
    assert c.get("/index.html", headers=AUTH).status_code == 404


def test_front_tambem_no_modo_desligada(cliente: Fabrica, pasta_web: Path) -> None:
    c = cliente(web_dir=pasta_web, autenticacao="desligada", api_token="")
    assert c.get("/", headers={"Host": "127.0.0.1:8000"}).text == INDEX
    assert c.get("/", headers={"Host": "intruso.example"}).status_code == 403


def test_caminhos_do_front(pasta_web: Path) -> None:
    assert caminhos_do_front(pasta_web) == frozenset({"/"} | {f"/{n}" for n in ARQUIVOS})


def test_pasta_sem_index_e_recusada(conn: sqlite3.Connection, tmp_path: Path) -> None:
    vazia = tmp_path / "vazia"
    vazia.mkdir()
    for pasta in (vazia, tmp_path / "nao-existe"):
        with pytest.raises(ConfigError, match="IMOVEIS_WEB_DIR"):
            create_app(
                Config(db_path=tmp_path / "x.db", api_token=TOKEN, web_dir=pasta),
                recursos=Recursos(conn),
            )


def test_config_le_imoveis_web_dir() -> None:
    assert Config.do_ambiente({}).web_dir is None
    assert Config.do_ambiente({"IMOVEIS_WEB_DIR": "  "}).web_dir is None
    assert Config.do_ambiente({"IMOVEIS_WEB_DIR": " /app/web "}).web_dir == Path("/app/web")


@pytest.fixture
def uvicorn_falso(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    chamadas: list[dict[str, Any]] = []

    def run(app: Any, **kw: Any) -> None:
        chamadas.append({"app": app, **kw})

    monkeypatch.setattr(cli.uvicorn, "run", run)
    return chamadas


def _banco_migrado(caminho: Path) -> Path:
    c = abrir(caminho)
    migrar(c, agora=T0)
    c.close()
    return caminho


def _ambiente(monkeypatch: pytest.MonkeyPatch, valores: Mapping[str, str]) -> None:
    for nome in (
        "IMOVEIS_AUTH",
        "IMOVEIS_HOST",
        "IMOVEIS_PORT",
        "IMOVEIS_VAPID_PRIVATE_KEY",
        "IMOVEIS_VAPID_SUBJECT",
    ):
        monkeypatch.delenv(nome, raising=False)
    for nome, valor in valores.items():
        monkeypatch.setenv(nome, valor)


def test_servir_com_o_front(
    tmp_path: Path,
    pasta_web: Path,
    monkeypatch: pytest.MonkeyPatch,
    uvicorn_falso: list[dict[str, Any]],
) -> None:
    db = _banco_migrado(tmp_path / "s.db")
    _ambiente(monkeypatch, {"IMOVEIS_API_TOKEN": TOKEN, "IMOVEIS_WEB_DIR": str(pasta_web)})
    assert cli.main(["--db", str(db), "servir"]) == 0
    assert len(uvicorn_falso) == 1


def test_servir_recusa_pasta_do_front_sem_index(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    uvicorn_falso: list[dict[str, Any]],
) -> None:
    db = _banco_migrado(tmp_path / "s.db")
    _ambiente(
        monkeypatch, {"IMOVEIS_API_TOKEN": TOKEN, "IMOVEIS_WEB_DIR": str(tmp_path / "nao-existe")}
    )
    assert cli.main(["--db", str(db), "servir"]) == 1
    assert "IMOVEIS_WEB_DIR" in capsys.readouterr().err
    assert uvicorn_falso == []
