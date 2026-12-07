"""Extrator ``rsc_json``: itens dentro de ``self.__next_f.push([1,"..."])`` (payload do Next.js)."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

from scraper_engine.errors import ExtractionError
from scraper_engine.paths import get_path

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


def _ausente(valor: Any) -> bool:
    return valor is None or (isinstance(valor, str | list | dict) and len(valor) == 0)


def extract_rsc_json(
    html: str,
    items_key: str,
    require: list[str] | tuple[str, ...] = (),
    total_key: str | None = None,
    page_size_key: str | None = None,
) -> RscExtraction:
    """Extrai o array ``items_key`` do payload RSC da página.

    - Sem marcador ou sem o array: ``ExtractionError`` (nunca lista vazia silenciosa).
      Um array presente porém vazio é uma página legitimamente sem itens.
    - ``require``: caminhos que o item precisa ter (não nulos/vazios); os demais são
      descartados e contados em ``descartados`` por motivo (``sem:<caminho>``,
      ``item_nao_objeto``).
    """
    texto = rsc_text(html)
    brutos = _maior_array(texto, items_key)
    if brutos is None:
        raise ExtractionError(f"array '{items_key}' não encontrado no payload da página")
    itens: list[dict[str, Any]] = []
    descartados: dict[str, int] = {}
    for bruto in brutos:
        if not isinstance(bruto, dict):
            motivo = "item_nao_objeto"
        else:
            faltando = next((k for k in require if _ausente(get_path(bruto, k))), None)
            motivo = "" if faltando is None else f"sem:{faltando}"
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
    )
