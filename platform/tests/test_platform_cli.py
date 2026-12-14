"""Comando ``scraper-platform`` e configuração ``IMOVEIS_*`` (D108 itens 7 e 8)."""

from __future__ import annotations

import functools
from pathlib import Path

import pytest
from scraper_engine import VerticalRegistrada
from scraper_platform import cli
from scraper_platform.catalogo_motor import sincronizar_catalogo_da_vertical
from scraper_platform.config import DB_PATH_PADRAO, Config, ConfigError
from scraper_platform.db import abrir, versao_atual


def test_config_padrao_e_variaveis() -> None:
    assert Config.do_ambiente({}) == Config(db_path=Path(DB_PATH_PADRAO), scheduler_enabled=True)
    c = Config.do_ambiente(
        {"IMOVEIS_DB_PATH": "dados/x.db", "IMOVEIS_SCHEDULER_ENABLED": "false", "IMOVEIS_TZ": "X"}
    )
    assert c == Config(db_path=Path("dados/x.db"), scheduler_enabled=False)
    assert Config.do_ambiente({"IMOVEIS_SCHEDULER_ENABLED": " 1 "}).scheduler_enabled
    assert Config.do_ambiente({"IMOVEIS_SCHEDULER_ENABLED": ""}).scheduler_enabled
    with pytest.raises(ConfigError, match="IMOVEIS_SCHEDULER_ENABLED"):
        Config.do_ambiente({"IMOVEIS_SCHEDULER_ENABLED": "talvez"})


def test_migrar_cria_o_banco_e_e_idempotente(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = tmp_path / "data" / "imoveis.db"
    assert cli.main(["--db", str(db), "migrar"]) == 0
    assert "0001" in capsys.readouterr().out
    assert cli.main(["--db", str(db), "migrar"]) == 0
    assert "em dia" in capsys.readouterr().out
    c = abrir(db)
    try:
        assert versao_atual(c) == 1
    finally:
        c.close()


def test_banco_vem_de_imoveis_db_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    db = tmp_path / "env.db"
    monkeypatch.setenv("IMOVEIS_DB_PATH", str(db))
    assert cli.main(["migrar"]) == 0
    assert db.exists()


def test_sincronizar(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    livros: VerticalRegistrada,
    capsys: pytest.CaptureFixture[str],
) -> None:
    db = tmp_path / "s.db"
    assert cli.main(["--db", str(db), "sincronizar", "livros"]) == 1  # sem banco
    assert "migrar" in capsys.readouterr().err
    cli.main(["--db", str(db), "migrar"])
    monkeypatch.setattr(
        cli,
        "sincronizar_catalogo_da_vertical",
        functools.partial(sincronizar_catalogo_da_vertical, vertical=livros),
    )
    monkeypatch.setattr(cli, "verticais_instaladas", lambda: ["livros"])
    assert cli.main(["--db", str(db), "sincronizar"]) == 0
    assert "livros: 2 fonte(s)" in capsys.readouterr().out
    assert cli.main(["--db", str(db), "sincronizar", "livros"]) == 0
    assert "alteradas: nenhuma" in capsys.readouterr().out


def test_sincronizar_vertical_desconhecida_e_erro(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = tmp_path / "s.db"
    cli.main(["--db", str(db), "migrar"])
    assert cli.main(["--db", str(db), "sincronizar", "nao-existe"]) == 1
    assert "VerticalError" in capsys.readouterr().err


def test_agendador_desligado_nao_sobe(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def nao_pode(*_: object, **__: object) -> None:
        raise AssertionError("o agendador não deveria subir")

    monkeypatch.setattr(cli, "rodar_agendador", nao_pode)
    monkeypatch.setenv("IMOVEIS_SCHEDULER_ENABLED", "false")
    assert cli.main(["--db", str(tmp_path / "x.db"), "agendador"]) == 0
    assert "desligado" in capsys.readouterr().err


def test_agendador_sem_banco_ou_nao_migrado(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("IMOVEIS_SCHEDULER_ENABLED", raising=False)
    assert cli.main(["--db", str(tmp_path / "x.db"), "agendador"]) == 1
    vazio = tmp_path / "vazio.db"
    abrir(vazio).close()
    assert cli.main(["--db", str(vazio), "agendador"]) == 1
    assert "BancoNaoMigradoError" in capsys.readouterr().err


def test_configuracao_invalida(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("IMOVEIS_SCHEDULER_ENABLED", "talvez")
    assert cli.main(["migrar"]) == 1
    assert "configuração inválida" in capsys.readouterr().err


def test_uso_invalido_sai_com_2() -> None:
    with pytest.raises(SystemExit) as exc:
        cli.main(["serve"])
    assert exc.value.code == 2
