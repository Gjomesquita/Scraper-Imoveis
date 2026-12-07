"""CLI ``scrape`` (M12, D53 a D57): em processo e por subprocesso.

Por subprocesso, a vertical de brinquedo é registrada de verdade por entry point: um
``*.dist-info`` temporário no ``PYTHONPATH`` declara ``livros = livros_brinquedo:VERTICAL``
no grupo ``scraper_engine.verticais``, sem instalar pacote nenhum.
"""

import io
import json
import os
import re
import subprocess
import sys
from importlib.metadata import EntryPoint
from pathlib import Path
from typing import Any

import pytest
from scraper_engine import GRUPO_VERTICAIS, VerticalRegistrada, descobrir_vertical
from scraper_engine.cli import CODIGO_POR_OUTCOME, main

TOY = Path(__file__).parent / "fixtures" / "toy"
SPEC = TOY / "livros.yaml"
P1 = (TOY / "pagina_1.html").as_uri()
P2 = (TOY / "pagina_2.html").as_uri()
ISO_UTC = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z")


def html_rsc(payload: Any) -> str:
    return f"<script>self.__next_f.push([1,{json.dumps(json.dumps(payload))}])</script>"


def _pagina(tmp_path: Path, nome: str, payload: Any) -> str:
    arq = tmp_path / nome
    arq.write_text(html_rsc(payload), encoding="utf-8")
    return arq.as_uri()


def _ausente(tmp_path: Path) -> str:
    return (tmp_path / "nao_existe.html").as_uri()


# ---------------------------------------------------------------- subprocesso


def _registra_toy(destino: Path) -> None:
    info = destino / "livros_brinquedo-0.0.0.dist-info"
    info.mkdir(parents=True)
    (info / "METADATA").write_text(
        "Metadata-Version: 2.1\nName: livros-brinquedo\nVersion: 0.0.0\n", encoding="utf-8"
    )
    (info / "entry_points.txt").write_text(
        f"[{GRUPO_VERTICAIS}]\nlivros = livros_brinquedo:VERTICAL\n", encoding="utf-8"
    )


class Saida:
    def __init__(self, proc: "subprocess.CompletedProcess[bytes]") -> None:
        self.codigo = proc.returncode
        self.stdout_bruto = proc.stdout
        self.itens = [json.loads(linha) for linha in proc.stdout.decode("utf-8").splitlines()]
        # stderr: só JSON, uma linha por registro
        self.stderr = [json.loads(linha) for linha in proc.stderr.decode("utf-8").splitlines()]

    @property
    def stats(self) -> dict[str, Any]:
        achados = [r for r in self.stderr if r.get("tipo") == "estatisticas"]
        assert len(achados) == 1
        return achados[0]

    @property
    def erros_log(self) -> list[str]:
        return [r["mensagem"] for r in self.stderr if r.get("nivel") == "ERROR"]


def _cli(tmp_path: Path, *args: str, registrar: bool = True, entrada: str | None = None) -> Saida:
    caminhos = [str(TOY)]
    if registrar:
        reg = tmp_path / "registro"
        if not reg.exists():
            _registra_toy(reg)
        caminhos.insert(0, str(reg))
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join([*caminhos, env.get("PYTHONPATH", "")])
    proc = subprocess.run(  # noqa: S603 (comando fixo: o próprio interpretador)
        [sys.executable, "-m", "scraper_engine", "scrape", *args],
        input=entrada.encode("utf-8") if entrada is not None else b"",
        capture_output=True,
        env=env,
        timeout=120,
        check=False,
    )
    return Saida(proc)


def test_subprocesso_ok_stdout_so_jsonl_e_stats_no_stderr(tmp_path: Path) -> None:
    s = _cli(tmp_path, "--spec", str(SPEC), "--url", P1, "--url", P2)
    assert s.codigo == 0
    assert b"\r" not in s.stdout_bruto
    assert s.stdout_bruto.endswith(b"\n")
    assert [i["id"] for i in s.itens] == ["101", "102", "103"]
    assert [i["centavos_por_pagina"] for i in s.itens] == [23.99, 482.03, 10000.01]
    assert all(ISO_UTC.fullmatch(i["coletado_em"]) for i in s.itens)
    assert list(s.itens[0])[-3:] == ["centavos_por_pagina", "atributos", "coletado_em"]
    st = s.stats
    assert st["outcome"] == "ok"
    assert st["codigo_saida"] == 0
    assert (st["fonte"], st["vertical"], st["bruto"]) == ("livraria-exemplo", "livros", False)
    assert (st["n_paginas"], st["itens_brutos"], st["itens"]) == (2, 4, 3)
    assert st["descartados_por_motivo"] == {"sem:bookId": 1}
    assert st["erros_schema"] == {}
    assert st["erros"] == []
    assert [p["status"] for p in st["paginas"]] == [200, 200]
    logs = [r for r in s.stderr if r.get("tipo") != "estatisticas"]
    assert logs
    assert all(set(r) >= {"ts", "nivel", "logger", "mensagem"} for r in logs)


def test_subprocesso_zero_verificado_sai_0(tmp_path: Path) -> None:
    url = _pagina(tmp_path, "vazia.html", {"page": {"totalBooks": 0, "books": []}})
    s = _cli(tmp_path, "--spec", str(SPEC), "--url", url)
    assert (s.codigo, s.itens, s.stats["outcome"]) == (0, [], "ok_empty_verified")


def test_subprocesso_parcial_sai_1_e_emite_os_itens(tmp_path: Path) -> None:
    s = _cli(tmp_path, "--spec", str(SPEC), "--url", P1, "--url", _ausente(tmp_path))
    assert s.codigo == 1
    assert [i["id"] for i in s.itens] == ["101", "102"]
    assert s.stats["outcome"] == "partial"
    assert [p["status"] for p in s.stats["paginas"]] == [200, 404]
    assert s.stats["erros"] == [f"{_ausente(tmp_path)}: HTTP 404"]


@pytest.mark.parametrize(
    "payload",
    [
        None,  # arquivo ausente (404)
        {"page": {"totalBooks": 5, "books": []}},  # vazio com total > 0
        {"page": {"books": []}},  # vazio sem total
    ],
)
def test_subprocesso_falha_nunca_parece_zero_resultados(tmp_path: Path, payload: Any) -> None:
    url = _ausente(tmp_path) if payload is None else _pagina(tmp_path, "p.html", payload)
    s = _cli(tmp_path, "--spec", str(SPEC), "--url", url)
    assert (s.codigo, s.itens, s.stats["outcome"]) == (2, [], "failed")


def test_subprocesso_spec_invalida_sai_2(tmp_path: Path) -> None:
    spec = tmp_path / "ruim.yaml"
    spec.write_text("source: x\n", encoding="utf-8")
    s = _cli(tmp_path, "--spec", str(spec), "--url", P1)
    assert (s.codigo, s.itens) == (2, [])
    assert any("spec inválida" in m for m in s.erros_log)
    assert not any(r.get("tipo") == "estatisticas" for r in s.stderr)


def test_subprocesso_vertical_nao_instalada_sai_2(tmp_path: Path) -> None:
    s = _cli(tmp_path, "--spec", str(SPEC), "--url", P1, registrar=False)
    assert (s.codigo, s.itens) == (2, [])
    assert any("não instalada" in m for m in s.erros_log)


def test_subprocesso_bruto_dispensa_a_vertical(tmp_path: Path) -> None:
    s = _cli(tmp_path, "--spec", str(SPEC), "--url", P1, "--bruto", registrar=False)
    assert s.codigo == 0
    assert [i["id"] for i in s.itens] == ["101", "102"]
    assert all("centavos_por_pagina" not in i for i in s.itens)
    assert s.stats["bruto"] is True


@pytest.mark.parametrize("url", ["https://outra.example/livros", "http://x.example/"])
def test_subprocesso_url_http_fora_dos_hosts_da_spec_sai_2_e_nao_busca(
    tmp_path: Path, url: str
) -> None:
    """S5a: http(s) é aceito só no host da spec (aqui o da `base_url`); fora dele é erro
    de uso, antes de qualquer requisição."""
    s = _cli(tmp_path, "--spec", str(SPEC), "--url", P1, "--url", url)
    assert (s.codigo, s.itens) == (2, [])
    assert any("fora dos hosts da spec" in m for m in s.erros_log)
    assert not any(r.get("tipo") == "estatisticas" for r in s.stderr)


def test_subprocesso_params_pelo_stdin(tmp_path: Path) -> None:
    s = _cli(
        tmp_path,
        "--spec",
        str(SPEC),
        "--url",
        P1,
        "--url",
        P2,
        "--params",
        "-",
        entrada='{"autor": "Machado de Assis"}',
    )
    assert s.codigo == 0
    assert [i["id"] for i in s.itens] == ["102"]
    assert s.stats["descartados_por_motivo"] == {"sem:bookId": 1, "pos:autor": 2}


def test_subprocesso_erro_de_argumento_sai_2_com_stderr_em_json(tmp_path: Path) -> None:
    s = _cli(tmp_path, "--spec", str(SPEC))
    assert (s.codigo, s.itens) == (2, [])
    assert any("--url" in m for m in s.erros_log)


# ---------------------------------------------------------------- em processo


def _toy(nome: str) -> VerticalRegistrada:
    sys.path.insert(0, str(TOY))
    try:
        ep = EntryPoint(name="livros", value="livros_brinquedo:VERTICAL", group=GRUPO_VERTICAIS)
        return descobrir_vertical(nome, [ep])
    finally:
        sys.path.remove(str(TOY))


def _main(*args: str, entrada: str = "") -> tuple[int, bytes, list[dict[str, Any]]]:
    out, err = io.BytesIO(), io.StringIO()
    codigo = main(
        ["scrape", *args],
        stdout=out,
        stderr=err,
        stdin=io.StringIO(entrada),
        carregar_vertical=_toy,
    )
    return codigo, out.getvalue(), [json.loads(x) for x in err.getvalue().splitlines()]


def test_codigo_por_outcome_segue_d53() -> None:
    assert CODIGO_POR_OUTCOME == {
        "ok": 0,
        "ok_empty_verified": 0,
        "ok_empty_filtered": 0,
        "partial": 1,
        "failed": 2,
        "skipped_breaker": 2,  # D66
        "skipped_budget": 2,  # D66
    }


def test_em_processo_filtro_que_zera_a_saida_sai_0() -> None:
    """D59: tudo descartado por filtro da vertical, sem erro, é zero legítimo."""
    codigo, out, err = _main(
        "--spec", str(SPEC), "--url", P1, "--params", '{"autor": "Ninguém Escreveu"}'
    )
    assert (codigo, out) == (0, b"")
    assert err[-1]["outcome"] == "ok_empty_filtered"


def test_em_processo_params_de_arquivo(tmp_path: Path) -> None:
    """D61: `--params @arquivo.json`."""
    arquivo = tmp_path / "params.json"
    arquivo.write_text('{"autor": "Douglas Adams"}', encoding="utf-8")
    codigo, out, _ = _main("--spec", str(SPEC), "--url", P1, "--params", f"@{arquivo}")
    assert codigo == 0
    assert [json.loads(x)["id"] for x in out.decode("utf-8").splitlines()] == ["101"]


def test_em_processo_params_de_arquivo_ausente_sai_2(tmp_path: Path) -> None:
    codigo, out, err = _main(
        "--spec", str(SPEC), "--url", P1, "--params", f"@{tmp_path / 'nao_existe.json'}"
    )
    assert (codigo, out) == (2, b"")
    assert any("não foi possível ler" in r["mensagem"] for r in err)


def test_logs_tem_ts_em_utc_com_z() -> None:
    """D64: `ts` dos logs em UTC com Z."""
    _, _, err = _main("--spec", str(SPEC), "--url", P1)
    logs = [r for r in err if "ts" in r]
    assert logs
    assert all(re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z", r["ts"]) for r in logs)


def test_em_processo_ok_com_params_inline() -> None:
    codigo, out, err = _main(
        "--spec", str(SPEC), "--url", P1, "--params", '{"autor": "Douglas Adams"}'
    )
    assert codigo == 0
    assert [json.loads(x)["id"] for x in out.decode("utf-8").splitlines()] == ["101"]
    assert err[-1]["tipo"] == "estatisticas"


@pytest.mark.parametrize(
    ("params", "trecho"), [("{nao json", "JSON válido"), ("[1, 2]", "objeto JSON")]
)
def test_em_processo_params_invalidos_saem_2(params: str, trecho: str) -> None:
    codigo, out, err = _main("--spec", str(SPEC), "--url", P1, "--params", params)
    assert (codigo, out) == (2, b"")
    assert any(trecho in r["mensagem"] for r in err)


@pytest.mark.parametrize("url", ["ftp://x/y", "pagina.html", "C:\\pagina.html"])
def test_em_processo_esquema_nao_suportado_sai_2(url: str) -> None:
    codigo, out, err = _main("--spec", str(SPEC), "--url", url)
    assert (codigo, out) == (2, b"")
    assert any("file://" in r["mensagem"] for r in err)


def test_em_processo_spec_de_outra_vertical_sai_2(tmp_path: Path) -> None:
    spec = tmp_path / "outra.yaml"
    texto = SPEC.read_text(encoding="utf-8").replace("vertical: livros", "vertical: discos")
    spec.write_text(texto, encoding="utf-8")

    def carrega(nome: str) -> VerticalRegistrada:
        return _toy("livros")  # registrada sob outro nome: o schema não bate com a spec

    out, err = io.BytesIO(), io.StringIO()
    codigo = main(
        ["scrape", "--spec", str(spec), "--url", P1],
        stdout=out,
        stderr=err,
        carregar_vertical=carrega,
    )
    assert (codigo, out.getvalue()) == (2, b"")
    assert "vertical 'discos'" in err.getvalue()


def test_em_processo_bruto_com_params_avisa_e_ignora() -> None:
    codigo, out, err = _main("--spec", str(SPEC), "--url", P1, "--bruto", "--params", '{"a": 1}')
    assert codigo == 0
    assert any(r.get("nivel") == "WARNING" and "--bruto" in r["mensagem"] for r in err)


def test_em_processo_diretorio_como_pagina_sai_2(tmp_path: Path) -> None:
    pasta = tmp_path / "pasta"
    pasta.mkdir()
    # Ler diretório: 404 em POSIX; PermissionError no Windows (exceção não mascarada).
    codigo, out, err = _main("--spec", str(SPEC), "--url", pasta.as_uri())
    assert (codigo, out) == (2, b"")
    assert err


def test_main_remove_o_handler_do_logger_raiz() -> None:
    import logging

    antes = list(logging.getLogger().handlers)
    _main("--spec", str(SPEC), "--url", P1)
    assert logging.getLogger().handlers == antes
