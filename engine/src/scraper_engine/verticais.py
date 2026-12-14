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
        modelo_params=ParamsDaVertical,    # opcional (D78): pydantic.BaseModel
        params_da_busca=para_a_url,        # opcional (D120): validados -> params da URL
    )

O CLI lê a spec, procura o entry point de nome ``spec.vertical``, carrega o objeto,
valida o ``vertical.yaml`` (``load_vertical``) e passa os pós-processadores e o schema ao
``Pipeline``. O objeto carregado precisa ser instância de ``VerticalRegistrada``; caso
contrário, ou se a vertical não estiver instalada, ou se o nome estiver registrado com
valores diferentes, a descoberta levanta ``VerticalError`` (no CLI, código de saída 2).

Modelo de parâmetros (D78): ``modelo_params`` é uma subclasse de ``pydantic.BaseModel``.
Quando o CLI monta as URLs pelo bloco ``search`` da spec (sem ``--url``), valida o objeto
de ``--params`` com ``valida_params``: erro de validação é erro de uso (código 2). O
resultado, ``model_dump(mode="json", exclude_none=True)``, é o que alimenta tanto o bloco
``search`` (marcadores e consulta) quanto os pós-processadores (``ContextoPos.params``).
Os nomes dos campos do modelo são os nomes usados nos marcadores ``{parametro}``, em
``search.maps``, ``search.expand`` e ``search.query.*.param``. Com ``--url`` (D54, D80) o
objeto segue sem validação, só para os pós-processadores.

Parâmetros da URL (D120 item 3): a vertical pode registrar ``params_da_busca``, uma função que
recebe os parâmetros validados e devolve os que montam as URLs (por exemplo, derivar uma lista
de um campo composto). Ela é aplicada depois da validação e antes de ``monta_buscas``, sobre
uma cópia: os parâmetros validados que seguem para os pós-processadores não mudam.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from importlib.metadata import EntryPoint, entry_points
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ValidationError

from scraper_engine.errors import ParamsError, VerticalError
from scraper_engine.postprocess import PosProcessador
from scraper_engine.spec.models import formata_erros_validacao

#: Grupo de entry points onde as verticais se registram.
GRUPO = "scraper_engine.verticais"


@dataclass(frozen=True)
class VerticalRegistrada:
    """O que uma vertical registra: o caminho do ``vertical.yaml``, os pós-processadores e,
    opcionalmente, o modelo Pydantic dos parâmetros de busca (D78) e a função que deriva deles
    os parâmetros das URLs (``params_da_busca``, D120). ``nome``, ``pasta_specs`` e ``fontes``
    dizem como a plataforma acha as specs da vertical (D101)."""

    vertical_yaml: Path
    posprocessadores: Sequence[PosProcessador] = field(default=())
    modelo_params: type[BaseModel] | None = None
    #: Nome de exibição da vertical (D101).
    nome: str = ""
    #: Pasta das specs das fontes da vertical (D101).
    pasta_specs: Path | None = None
    #: Nomes dos arquivos de spec, relativos a ``pasta_specs`` (D101).
    fontes: Sequence[str] = field(default=())
    #: Parâmetros validados -> parâmetros para montar as URLs (D120 item 3); opcional.
    params_da_busca: Callable[[Mapping[str, Any]], Mapping[str, Any]] | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "vertical_yaml", Path(self.vertical_yaml))
        object.__setattr__(self, "posprocessadores", tuple(self.posprocessadores))
        if self.pasta_specs is not None:
            object.__setattr__(self, "pasta_specs", Path(self.pasta_specs))
        if isinstance(self.fontes, (str, Path)):
            raise TypeError("fontes deve ser uma sequência de nomes de arquivo, não um só")
        object.__setattr__(self, "fontes", tuple(str(f) for f in self.fontes))
        modelo = self.modelo_params
        if modelo is not None and not (isinstance(modelo, type) and issubclass(modelo, BaseModel)):
            raise TypeError("modelo_params deve ser uma subclasse de pydantic.BaseModel")
        if self.params_da_busca is not None and not callable(self.params_da_busca):
            raise TypeError("params_da_busca deve ser uma função")


def valida_params(modelo: type[BaseModel], params: Any) -> dict[str, Any]:
    """Valida ``params`` com o modelo da vertical; devolve o objeto validado como JSON.

    Campos nulos saem do dicionário (ausente e nulo valem o mesmo para o ``search`` e para
    os pós-processadores). Erro de validação levanta ``ParamsError`` com um erro por linha.
    """
    try:
        validado = modelo.model_validate(params)
    except ValidationError as exc:
        detalhe = formata_erros_validacao(exc)
        raise ParamsError(f"--params inválido para {modelo.__name__}:\n{detalhe}") from exc
    return validado.model_dump(mode="json", exclude_none=True)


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
