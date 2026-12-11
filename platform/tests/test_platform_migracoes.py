"""Runner de migrações e conexão: do zero, idempotência, checksum, backup, atomicidade."""

from __future__ import annotations

import hashlib
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from scraper_platform.db import (
    DIRETORIO_MIGRACOES,
    MigracaoErro,
    SqliteAntigoErro,
    abrir,
    confere_versao_sqlite,
    listar_migracoes,
    migrar,
    transacao,
    versao_atual,
)

T0 = datetime(2026, 12, 7, 12, 0, 0, tzinfo=UTC)


def em(minutos: int) -> datetime:
    return T0 + timedelta(minutes=minutos)


def _tabelas(conn: sqlite3.Connection) -> set[str]:
    return {
        r["name"]
        for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        if not r["name"].startswith("sqlite_")
    }


def _pasta_com(tmp_path: Path, **arquivos: str) -> Path:
    pasta = tmp_path / "migs"
    pasta.mkdir()
    for nome, sql in arquivos.items():
        (pasta / f"{nome}.sql").write_text(sql, encoding="utf-8", newline="\n")
    return pasta


def test_migra_do_zero_cria_o_modelo_e_registra_a_versao(tmp_path: Path) -> None:
    conn = abrir(tmp_path / "p.db")
    assert versao_atual(conn) == 0
    assert migrar(conn, agora=T0) == [1]
    assert {
        "schema_version",
        "vertical",
        "dominio",
        "fonte",
        "fonte_saude",
        "requisicao_log",
        "tipo_imovel",
        "monitoramento",
        "monitoramento_fonte",
        "verificacao",
        "anuncio",
        "oferta",
        "presenca",
        "marca_anuncio",
        "evento",
        "push_assinatura",
    } <= _tabelas(conn)
    linha = conn.execute("SELECT * FROM schema_version").fetchone()
    assert (linha["versao"], linha["nome"], linha["aplicado_em"]) == (
        1,
        "inicial",
        "2026-12-07T12:00:00Z",
    )
    arquivo = DIRETORIO_MIGRACOES / "0001_inicial.sql"
    assert linha["checksum"] == hashlib.sha256(arquivo.read_bytes()).hexdigest()
    assert versao_atual(conn) == 1
    assert conn.execute("SELECT COUNT(*) FROM tipo_imovel").fetchone()[0] == 5
    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    conn.close()


def test_schema_version_e_criada_so_pelo_runner() -> None:
    sql = (DIRETORIO_MIGRACOES / "0001_inicial.sql").read_text(encoding="utf-8")
    assert "CREATE TABLE IF NOT EXISTS schema_version" not in sql
    assert "CREATE TABLE schema_version" not in sql


def test_migrar_e_idempotente_e_nao_faz_backup(caminho_banco: Path) -> None:
    conn = abrir(caminho_banco)
    assert migrar(conn, agora=T0) == [1]
    assert migrar(conn, agora=em(5)) == []
    assert conn.execute("SELECT COUNT(*) FROM schema_version").fetchone()[0] == 1
    assert list(caminho_banco.parent.glob("*.bak")) == []
    conn.close()


def test_a_copia_do_pacote_e_a_migracao_aprovada_menos_a_duplicata() -> None:
    """A cópia do pacote só difere da origem histórica no cabeçalho e no ``schema_version``."""
    origem = Path(__file__).resolve().parents[2] / "docs/plano/ddl-v2/migrations/0001_inicial.sql"
    if not origem.exists():  # clone sem docs/plano
        pytest.skip("origem histórica ausente")
    copia = (DIRETORIO_MIGRACOES / "0001_inicial.sql").read_text(encoding="utf-8")

    def corpo(texto: str) -> str:
        return texto[texto.index("-- Catalogo (espelho") :]

    assert corpo(copia) == corpo(origem.read_text(encoding="utf-8"))


def test_migracao_editada_depois_de_aplicada_e_recusada(tmp_path: Path) -> None:
    pasta = _pasta_com(tmp_path, **{"0001_a": "CREATE TABLE a (x INTEGER);"})
    conn = abrir(tmp_path / "p.db")
    migrar(conn, agora=T0, diretorio=pasta)
    (pasta / "0001_a.sql").write_text("CREATE TABLE a (x INTEGER, y INTEGER);", encoding="utf-8")
    with pytest.raises(MigracaoErro, match="editada"):
        migrar(conn, agora=em(1), diretorio=pasta)
    conn.close()


def test_checksum_ignora_fim_de_linha_do_windows(tmp_path: Path) -> None:
    pasta = _pasta_com(tmp_path, **{"0001_a": "CREATE TABLE a (x INTEGER);\n-- fim\n"})
    conn = abrir(tmp_path / "p.db")
    migrar(conn, agora=T0, diretorio=pasta)
    (pasta / "0001_a.sql").write_bytes(b"CREATE TABLE a (x INTEGER);\r\n-- fim\r\n")
    assert migrar(conn, agora=em(1), diretorio=pasta) == []
    conn.close()


def test_banco_mais_novo_que_o_codigo_e_recusado(tmp_path: Path) -> None:
    pasta = _pasta_com(tmp_path, **{"0001_a": "CREATE TABLE a (x INTEGER);"})
    conn = abrir(tmp_path / "p.db")
    migrar(conn, agora=T0, diretorio=pasta)
    conn.execute(
        "INSERT INTO schema_version VALUES (2, 'futura', ?, '2026-12-08T00:00:00Z')", ("0" * 64,)
    )
    with pytest.raises(MigracaoErro, match="mais novo"):
        migrar(conn, agora=em(1), diretorio=pasta)
    conn.close()


def test_numeracao_com_buraco_ou_nome_invalido_e_recusada(tmp_path: Path) -> None:
    pasta = _pasta_com(tmp_path, **{"0001_a": "SELECT 1;", "0003_c": "SELECT 1;"})
    with pytest.raises(MigracaoErro, match="buraco"):
        listar_migracoes(pasta)
    pasta2 = tmp_path / "outra"
    pasta2.mkdir()
    (pasta2 / "inicial.sql").write_text("SELECT 1;", encoding="utf-8")
    with pytest.raises(MigracaoErro, match="inválido"):
        listar_migracoes(pasta2)


def test_migracao_que_falha_desfaz_tudo_e_preserva_as_anteriores(tmp_path: Path) -> None:
    pasta = _pasta_com(
        tmp_path,
        **{
            "0001_a": "CREATE TABLE a (x INTEGER);",
            "0002_b": "CREATE TABLE b (x INTEGER); INSERT INTO nao_existe VALUES (1);",
        },
    )
    conn = abrir(tmp_path / "p.db")
    with pytest.raises(MigracaoErro, match="0002"):
        migrar(conn, agora=T0, diretorio=pasta)
    assert "a" in _tabelas(conn)
    assert "b" not in _tabelas(conn)
    assert versao_atual(conn) == 1
    assert not conn.in_transaction
    conn.close()


def test_backup_antes_de_migrar_banco_com_historico(tmp_path: Path) -> None:
    pasta = _pasta_com(tmp_path, **{"0001_a": "CREATE TABLE a (x INTEGER);"})
    banco = tmp_path / "p.db"
    conn = abrir(banco)
    migrar(conn, agora=T0, diretorio=pasta)
    conn.execute("INSERT INTO a VALUES (7)")
    assert list(tmp_path.glob("*.bak")) == []  # banco vazio de histórico: sem backup
    (pasta / "0002_b.sql").write_text("CREATE TABLE b (y INTEGER);", encoding="utf-8")
    assert migrar(conn, agora=em(1), diretorio=pasta) == [2]
    backups = list(tmp_path.glob("p.db.pre-0002.*.bak"))
    assert len(backups) == 1
    copia = sqlite3.connect(backups[0])
    assert copia.execute("SELECT x FROM a").fetchall() == [(7,)]
    assert copia.execute("SELECT name FROM sqlite_master WHERE name = 'b'").fetchall() == []
    copia.close()
    conn.close()


def test_destino_de_backup_existente_nao_quebra_nem_e_reaproveitado(tmp_path: Path) -> None:
    pasta = _pasta_com(tmp_path, **{"0001_a": "CREATE TABLE a (x INTEGER);"})
    banco = tmp_path / "p.db"
    conn = abrir(banco)
    migrar(conn, agora=T0, diretorio=pasta)
    antigo = tmp_path / "p.db.pre-0002.20261207T120000Z.bak"
    antigo.write_bytes(b"backup antigo, nao e um banco")
    (pasta / "0002_b.sql").write_text("CREATE TABLE b (y INTEGER);", encoding="utf-8")
    assert migrar(conn, agora=T0, diretorio=pasta) == [2]
    assert antigo.read_bytes() == b"backup antigo, nao e um banco"
    novos = [p for p in tmp_path.glob("p.db.pre-0002.*.bak") if p != antigo]
    assert len(novos) == 1
    assert sqlite3.connect(novos[0]).execute("SELECT COUNT(*) FROM a").fetchone() == (0,)
    conn.close()


def test_conexao_liga_wal_chaves_estrangeiras_e_busy_timeout(caminho_banco: Path) -> None:
    conn = abrir(caminho_banco)
    assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    assert conn.execute("PRAGMA busy_timeout").fetchone()[0] == 5000
    leitura = abrir(caminho_banco, somente_leitura=True)
    with pytest.raises(sqlite3.OperationalError):
        leitura.execute("CREATE TABLE x (y INTEGER)")
    leitura.close()
    conn.close()


def test_recusa_sqlite_abaixo_de_3_37() -> None:
    with pytest.raises(SqliteAntigoErro, match="3.36.0"):
        confere_versao_sqlite((3, 36, 0))
    confere_versao_sqlite((3, 37, 0))


def test_transacao_faz_rollback_se_o_bloco_levanta(conn: sqlite3.Connection) -> None:
    with pytest.raises(RuntimeError, match="falhou"), transacao(conn):
        conn.execute(
            "INSERT INTO dominio (host, atualizado_em) VALUES ('a.com', '2026-12-07T12:00:00Z')"
        )
        raise RuntimeError("falhou")
    assert conn.execute("SELECT COUNT(*) FROM dominio").fetchone()[0] == 0
    with transacao(conn):
        conn.execute(
            "INSERT INTO dominio (host, atualizado_em) VALUES ('a.com', '2026-12-07T12:00:00Z')"
        )
        with pytest.raises(RuntimeError, match="já existe"), transacao(conn):
            pass
    assert conn.execute("SELECT COUNT(*) FROM dominio").fetchone()[0] == 1


def test_o_wheel_inclui_a_migracao() -> None:
    """A migração mora dentro do pacote (D103 item 6), então o hatch a empacota junto."""
    assert DIRETORIO_MIGRACOES.is_dir()
    assert DIRETORIO_MIGRACOES.parent.name == "scraper_platform"
    assert [m.nome for m in listar_migracoes()] == ["inicial"]
