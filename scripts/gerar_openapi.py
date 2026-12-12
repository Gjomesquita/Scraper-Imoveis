"""Gera o ``openapi.json`` da API para o front gerar os tipos (D114 item 4, D115 item 8).

Monta a aplicação com ``create_app`` e uma configuração fictícia: sem servidor, sem banco (o
``lifespan`` não roda) e sem o token de verdade. O resultado é determinístico (mesmo código,
mesmo arquivo) e fica versionado em ``web/src/api/openapi.json``.

Uso, na raiz::

    uv run python scripts/gerar_openapi.py           # grava o arquivo
    uv run python scripts/gerar_openapi.py --check   # sai com 1 se o versionado está desatualizado
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from scraper_platform.api import create_app
from scraper_platform.config import TOKEN_MINIMO, Config

RAIZ = Path(__file__).resolve().parent.parent
#: Onde o front lê o esquema (``openapi-typescript``, D115 item 8).
DESTINO = RAIZ / "web" / "src" / "api" / "openapi.json"


def gerar_openapi() -> str:
    """O ``openapi.json`` como texto: UTF-8, indentado, terminado em nova linha."""
    config = Config(db_path=Path("nao-usado.db"), api_token="0" * TOKEN_MINIMO)
    esquema = create_app(config).openapi()
    return json.dumps(esquema, ensure_ascii=False, indent=2) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument(
        "--check", action="store_true", help="não grava; sai com 1 se o arquivo difere"
    )
    parser.add_argument("--destino", type=Path, default=DESTINO)
    args = parser.parse_args(argv)
    texto = gerar_openapi()
    destino: Path = args.destino
    if args.check:
        atual = destino.read_text(encoding="utf-8") if destino.exists() else None
        if atual != texto:
            sys.stderr.write(
                f"{destino} está desatualizado; rode: uv run python scripts/gerar_openapi.py\n"
            )
            return 1
        return 0
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(texto, encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
