"""Testes da regra de dependência entre pacotes (scripts/check_architecture.py)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from check_architecture import find_violations

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPT = REPO_ROOT / "scripts" / "check_architecture.py"


def _write(path: Path, content: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def _run_cli(root: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603 - executável e argumentos controlados pelo teste
        [sys.executable, str(SCRIPT), str(root)],
        capture_output=True,
        text=True,
        check=False,
    )


def test_repositorio_real_nao_tem_violacoes() -> None:
    assert find_violations(REPO_ROOT) == []


def test_cli_no_repositorio_real_sai_com_zero() -> None:
    result = _run_cli(REPO_ROOT)
    assert result.returncode == 0, result.stderr


def test_detecta_engine_importando_platform(tmp_path: Path) -> None:
    bad = _write(
        tmp_path / "engine/src/scraper_engine/x.py",
        "import os\n\nfrom scraper_platform import y\n",
    )

    violations = find_violations(tmp_path)

    assert len(violations) == 1
    v = violations[0]
    assert v.path == bad
    assert v.line == 3
    assert v.package == "scraper_engine"
    assert v.imported == "scraper_platform"


def test_detecta_todas_as_formas_de_import(tmp_path: Path) -> None:
    _write(
        tmp_path / "engine/src/scraper_engine/sub/x.py",
        "import scraper_imoveis\n"
        "import scraper_platform.api as api\n"
        "from scraper_platform.db import conn\n",
    )
    _write(
        tmp_path / "verticals/imoveis/src/scraper_imoveis/x.py",
        "def f() -> None:\n    from scraper_platform import z\n",
    )
    _write(
        tmp_path / "platform/src/scraper_platform/x.py",
        "from scraper_imoveis.postprocess import register\n",
    )

    found = {(v.package, v.imported, v.line) for v in find_violations(tmp_path)}

    assert found == {
        ("scraper_engine", "scraper_imoveis", 1),
        ("scraper_engine", "scraper_platform.api", 2),
        ("scraper_engine", "scraper_platform.db", 3),
        ("scraper_imoveis", "scraper_platform", 2),
        ("scraper_platform", "scraper_imoveis.postprocess", 1),
    }


def test_imports_permitidos_nao_acusam(tmp_path: Path) -> None:
    _write(
        tmp_path / "platform/src/scraper_platform/x.py",
        "import scraper_engine\nfrom scraper_engine.fetch import get\n",
    )
    _write(
        tmp_path / "verticals/imoveis/src/scraper_imoveis/x.py",
        "from scraper_engine import spec\nfrom . import local\n",
    )
    # Nome parecido, mas outro pacote de topo: não é violação.
    _write(tmp_path / "engine/src/scraper_engine/x.py", "import scraper_platformx\n")

    assert find_violations(tmp_path) == []
    assert _run_cli(tmp_path).returncode == 0


def test_cli_sai_com_um_e_lista_arquivo_linha(tmp_path: Path) -> None:
    _write(tmp_path / "engine/src/scraper_engine/x.py", "from scraper_platform import y\n")

    result = _run_cli(tmp_path)

    assert result.returncode == 1
    assert "engine/src/scraper_engine/x.py:1" in result.stderr
    assert "scraper_platform" in result.stderr
