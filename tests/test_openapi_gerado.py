"""D114 item 4: o ``openapi.json`` versionado em ``web/`` é o gerado de ``create_app``.

Acusa o desvio: mudou a API, rode ``uv run python scripts/gerar_openapi.py`` e versione o
arquivo (o front gera os tipos a partir dele, D115 item 8).
"""

from __future__ import annotations

import json
from pathlib import Path

import gerar_openapi


def test_openapi_versionado_e_o_gerado() -> None:
    assert gerar_openapi.DESTINO.exists(), "rode: uv run python scripts/gerar_openapi.py"
    versionado = gerar_openapi.DESTINO.read_text(encoding="utf-8")
    assert versionado == gerar_openapi.gerar_openapi(), (
        "openapi.json desatualizado; rode: uv run python scripts/gerar_openapi.py"
    )


def test_geracao_e_deterministica_e_sem_token(tmp_path: Path) -> None:
    destino = tmp_path / "openapi.json"
    assert gerar_openapi.main(["--destino", str(destino)]) == 0
    primeira = destino.read_bytes()
    assert gerar_openapi.main(["--destino", str(destino)]) == 0
    assert destino.read_bytes() == primeira
    assert b"\r" not in primeira
    assert gerar_openapi.main(["--check", "--destino", str(destino)]) == 0
    esquema = json.loads(primeira)
    assert gerar_openapi.TOKEN_MINIMO * "0" not in primeira.decode()
    assert {"/health", "/monitoramentos/{monitoramento_id}/ofertas"} <= set(esquema["paths"])


def test_check_acusa_desvio(tmp_path: Path) -> None:
    destino = tmp_path / "openapi.json"
    assert gerar_openapi.main(["--check", "--destino", str(destino)]) == 1
    destino.write_text("{}\n", encoding="utf-8")
    assert gerar_openapi.main(["--check", "--destino", str(destino)]) == 1
