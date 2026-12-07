"""Verifica a regra de dependência entre os pacotes do monorepo.

O uv não impede um membro do workspace de importar o que outro declarou, então a regra
é conferida estaticamente: o script percorre, com ``ast``, os ``.py`` sob
``engine/src``, ``platform/src`` e ``verticals/*/src`` e acusa importações proibidas.

Regra (seção 2.3 do plano):

- ``scraper_engine`` não importa ``scraper_platform`` nem ``scraper_imoveis``;
- ``scraper_imoveis`` não importa ``scraper_platform``;
- ``scraper_platform`` não importa ``scraper_imoveis`` (descobre verticais por entry points).

Uso: ``uv run python scripts/check_architecture.py [RAIZ]``. Sai com código 1 se houver
violações, listando ``arquivo:linha``; 0 caso contrário.
"""

from __future__ import annotations

import ast
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

#: Para cada pacote, os pacotes de topo que ele NÃO pode importar.
FORBIDDEN: dict[str, frozenset[str]] = {
    "scraper_engine": frozenset({"scraper_platform", "scraper_imoveis"}),
    "scraper_imoveis": frozenset({"scraper_platform"}),
    "scraper_platform": frozenset({"scraper_imoveis"}),
}

#: Diretórios (relativos à raiz) onde ficam os códigos-fonte dos pacotes.
SOURCE_GLOBS: tuple[str, ...] = ("engine/src", "platform/src", "verticals/*/src")


@dataclass(frozen=True)
class Violation:
    """Uma importação proibida encontrada no código-fonte."""

    path: Path
    line: int
    package: str
    imported: str

    def format(self, root: Path) -> str:
        try:
            shown = self.path.relative_to(root)
        except ValueError:
            shown = self.path
        return f"{shown.as_posix()}:{self.line}: {self.package} não pode importar {self.imported}"


def _source_dirs(root: Path) -> Iterator[Path]:
    for pattern in SOURCE_GLOBS:
        yield from sorted(p for p in root.glob(pattern) if p.is_dir())


def _owner_package(src_dir: Path, file: Path) -> str:
    """Pacote de topo ao qual o arquivo pertence (primeiro componente sob ``src``)."""
    return file.relative_to(src_dir).parts[0].removesuffix(".py")


def _imported_modules(tree: ast.AST) -> Iterator[tuple[int, str]]:
    """Gera (linha, módulo) para cada ``import x`` e ``from x[.y] import z`` absolutos."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield node.lineno, alias.name
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            yield node.lineno, node.module


def check_file(path: Path, package: str) -> list[Violation]:
    """Devolve as violações de um único arquivo pertencente a ``package``."""
    forbidden = FORBIDDEN.get(package)
    if not forbidden:
        return []
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    found: list[Violation] = []
    for line, module in _imported_modules(tree):
        top = module.split(".", 1)[0]
        if top in forbidden:
            found.append(Violation(path=path, line=line, package=package, imported=module))
    return found


def find_violations(root: Path) -> list[Violation]:
    """Varre os fontes sob ``root`` e devolve todas as importações proibidas."""
    violations: list[Violation] = []
    for src_dir in _source_dirs(root):
        for file in sorted(src_dir.rglob("*.py")):
            violations.extend(check_file(file, _owner_package(src_dir, file)))
    return violations


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    root = Path(args[0]) if args else Path(__file__).resolve().parent.parent
    root = root.resolve()
    violations = find_violations(root)
    if violations:
        sys.stderr.write(f"Regra de dependência violada ({len(violations)} ocorrência(s)):\n")
        for v in violations:
            sys.stderr.write(f"  {v.format(root)}\n")
        return 1
    sys.stdout.write("check_architecture: nenhuma violação da regra de dependência.\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
