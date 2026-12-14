"""Descoberta de verticais por *entry point* (D55).

O engine não importa nenhuma vertical. Cada vertical se registra no grupo de entry
points ``scraper_engine.verticais``, com o **nome igual ao** ``vertical:`` **da spec**,
apontando para um objeto ``VerticalRegistrada``::

    # pyproject.toml da vertical
    [project.entry-points."scraper_engine.verticais"]
    livros = "pacote_da_vertical:VERTICAL"

    # pacote_da_vertical/__init__.py
    from scraper_engine import VerticalRegistrada

    VERTICAL = VerticalRegistrada(
        vertical_yaml=Path(__file__).with_name("vertical.yaml"),
        posprocessadores=(pos_1, pos_2),   # aplicados nesta ordem
    )

O CLI lê a spec, procura o entry point de nome ``spec.vertical``, carrega o objeto,
valida o ``vertical.yaml`` (``load_vertical``) e passa os pós-processadores e o schema ao
``Pipeline``. O objeto carregado precisa ser instância de ``VerticalRegistrada``; caso
contrário, ou se a vertical não estiver instalada, ou se o nome estiver registrado com
valores diferentes, a descoberta levanta ``VerticalError`` (no CLI, código de saída 2).
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from importlib.metadata import EntryPoint, entry_points
from pathlib import Path

from scraper_engine.errors import VerticalError
from scraper_engine.postprocess import PosProcessador

#: Grupo de entry points onde as verticais se registram.
GRUPO = "scraper_engine.verticais"


@dataclass(frozen=True)
class VerticalRegistrada:
    """O que uma vertical registra: o caminho do ``vertical.yaml`` e os pós-processadores."""

    vertical_yaml: Path
    posprocessadores: Sequence[PosProcessador] = field(default=())

    def __post_init__(self) -> None:
        object.__setattr__(self, "vertical_yaml", Path(self.vertical_yaml))
        object.__setattr__(self, "posprocessadores", tuple(self.posprocessadores))


def descobrir_vertical(nome: str, pontos: Iterable[EntryPoint] | None = None) -> VerticalRegistrada:
    """Carrega a vertical registrada como ``nome`` no grupo ``GRUPO``.

    ``pontos`` permite injetar os entry points (testes); por padrão, os instalados.
    """
    if pontos is None:
        pontos = entry_points(group=GRUPO)
    achados = {p.value: p for p in pontos if p.name == nome}
    if not achados:
        raise VerticalError(
            f"vertical {nome!r} não instalada (nenhum entry point {nome!r} no grupo {GRUPO!r})"
        )
    if len(achados) > 1:
        valores = ", ".join(sorted(achados))
        raise VerticalError(f"vertical {nome!r} registrada mais de uma vez: {valores}")
    ponto = next(iter(achados.values()))
    try:
        obj = ponto.load()
    except Exception as exc:
        raise VerticalError(
            f"vertical {nome!r}: falha ao carregar {ponto.value!r} ({type(exc).__name__}: {exc})"
        ) from exc
    if not isinstance(obj, VerticalRegistrada):
        raise VerticalError(
            f"vertical {nome!r}: {ponto.value!r} é {type(obj).__name__}, "
            "esperado VerticalRegistrada"
        )
    return obj
