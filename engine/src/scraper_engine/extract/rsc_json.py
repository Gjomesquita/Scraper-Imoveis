"""Extrator ``rsc_json``: itens dentro de ``self.__next_f.push([1,"..."])`` (payload do Next.js)."""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from scraper_engine.errors import ExtractionError
from scraper_engine.extract.exclusao import ausente, motivo_de_exclusao
from scraper_engine.paths import get_path
from scraper_engine.spec.models import ExcludeSpec

_PUSH = re.compile(r'self\.__next_f\.push\(\[1,"(.*?)"\]\)\s*</script>', re.DOTALL)
_DECODER = json.JSONDecoder()


@dataclass
class RscExtraction:
    """Resultado da extração de uma página."""

    itens: list[dict[str, Any]]
    itens_brutos: int
    descartados: dict[str, int] = field(default_factory=dict)
    total: int | None = None
    page_size: int | None = None
    #: Itens tirados pelas regras de ``exclude`` (D87); também estão em ``descartados``.
    excluidos: int = 0
    #: Valor de ``canonical_key`` no payload (D90); nulo sem a chave ou sem o valor.
    canonico: str | None = None
    #: Valor de ``page_index_key`` no payload (D91); nulo sem a chave ou sem o valor.
    indice_pagina: int | None = None
    #: ``expansion_key`` presente no payload com valor não vazio (D121 item 3).
    expandida: bool = False

    @property
    def considerados(self) -> int:
        """Itens brutos que contam no denominador de ``min_valid_ratio`` (sem os excluídos)."""
        return self.itens_brutos - self.excluidos


def rsc_text(html: str) -> str:
    """Concatena o conteúdo decodificado de todos os ``push([1,"..."])`` da página.

    Levanta ``ExtractionError`` se não houver nenhum (marcador ausente).
    """
    partes: list[str] = []
    achou = False
    for m in _PUSH.finditer(html):
        achou = True
        try:
            partes.append(json.loads('"' + m.group(1) + '"'))
        except json.JSONDecodeError:
            continue  # pedaço malformado: ignora, os demais ainda valem
    if not achou:
        raise ExtractionError('marcador self.__next_f.push([1,"..."]) não encontrado na página')
    return "".join(partes)


def _padrao_chave(chave: str, valor: str) -> str:
    return '"' + re.escape(chave) + r'"\s*:\s*' + valor


def _maior_array(texto: str, chave: str) -> list[Any] | None:
    """Maior array JSON de ``"<chave>":[...]``; ``None`` se nenhum puder ser lido."""
    melhor: list[Any] | None = None
    for m in re.finditer(_padrao_chave(chave, r"\["), texto):
        try:
            arr, _ = _DECODER.raw_decode(texto, m.end() - 1)
        except json.JSONDecodeError:
            continue
        if isinstance(arr, list) and (melhor is None or len(arr) > len(melhor)):
            melhor = arr
    return melhor


def _inteiro(texto: str, chave: str) -> int | None:
    m = re.search(_padrao_chave(chave, r"(\d+)"), texto)
    return int(m.group(1)) if m else None


def _texto(texto: str, chave: str) -> str | None:
    """Primeiro texto JSON de ``"<chave>":"..."``; ``None`` se não houver."""
    for m in re.finditer(_padrao_chave(chave, '"'), texto):
        try:
            valor, _ = _DECODER.raw_decode(texto, m.end() - 1)
        except json.JSONDecodeError:
            continue
        if isinstance(valor, str):
            return valor
    return None


def _presente(texto: str, chave: str) -> bool:
    """Se ``"<chave>":`` aparece com um valor JSON não vazio (nem nulo, falso, ``""``, ``[]``
    ou ``{}``)."""
    for m in re.finditer(_padrao_chave(chave, ""), texto):
        try:
            valor, _ = _DECODER.raw_decode(texto, m.end())
        except json.JSONDecodeError:
            continue
        if valor is not False and not ausente(valor):
            return True
    return False


def extract_rsc_json(
    html: str,
    items_key: str,
    require: list[str] | tuple[str, ...] = (),
    total_key: str | None = None,
    page_size_key: str | None = None,
    *,
    exclude: Sequence[ExcludeSpec] = (),
    canonical_key: str | None = None,
    page_index_key: str | None = None,
    expansion_key: str | None = None,
) -> RscExtraction:
    """Extrai o array ``items_key`` do payload RSC da página.

    - Sem marcador ou sem o array: ``ExtractionError`` (nunca lista vazia silenciosa).
      Um array presente porém vazio é uma página legitimamente sem itens.
    - ``require``: caminhos que o item precisa ter (não nulos/vazios); os demais são
      descartados e contados em ``descartados`` por motivo (``sem:<caminho>``,
      ``item_nao_objeto``).
    - ``exclude`` (D87): depois do ``require``, o item que casa uma regra sai e é contado
      como ``exclude:<motivo>`` (a primeira regra que casa vence) e em ``excluidos``.
    - ``canonical_key``/``page_index_key`` (D90, D91): lidos do payload, sem conferência aqui.
    - ``expansion_key`` (D121 item 3): ``expandida`` diz se a chave está no payload com valor
      não vazio; quem pagina decide o que fazer.
    """
    texto = rsc_text(html)
    brutos = _maior_array(texto, items_key)
    if brutos is None:
        raise ExtractionError(f"array '{items_key}' não encontrado no payload da página")
    itens: list[dict[str, Any]] = []
    descartados: dict[str, int] = {}
    excluidos = 0
    for bruto in brutos:
        if not isinstance(bruto, dict):
            motivo = "item_nao_objeto"
        else:
            faltando = next((k for k in require if ausente(get_path(bruto, k))), None)
            motivo = "" if faltando is None else f"sem:{faltando}"
            if not motivo:
                regra = motivo_de_exclusao(bruto, exclude)
                if regra is not None:
                    motivo = f"exclude:{regra}"
                    excluidos += 1
        if motivo:
            descartados[motivo] = descartados.get(motivo, 0) + 1
        else:
            itens.append(bruto)
    return RscExtraction(
        itens=itens,
        itens_brutos=len(brutos),
        descartados=descartados,
        total=_inteiro(texto, total_key) if total_key else None,
        page_size=_inteiro(texto, page_size_key) if page_size_key else None,
        excluidos=excluidos,
        canonico=_texto(texto, canonical_key) if canonical_key else None,
        indice_pagina=_inteiro(texto, page_index_key) if page_index_key else None,
        expandida=_presente(texto, expansion_key) if expansion_key else False,
    )
