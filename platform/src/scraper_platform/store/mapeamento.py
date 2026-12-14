"""Mapeamento do item da vertical de imóveis para ``anuncio`` e ``oferta`` (D99, D100).

O item vem no formato da D51/D52 (nomes das colunas, ``atributos`` aninhado). Cada item é
conferido contra as restrições da tabela antes de gravar: o que as viola vira ``ItemInvalido``
e é contado nas estatísticas (``itens_invalidos``), sem derrubar a verificação.
"""

from __future__ import annotations

import json
import re
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from scraper_platform.tempo import iso_z_valido, normaliza_iso_z

#: Campos que compõem a ``chave_estado``, em ordem fixa (D99). Mudar a lista só por nova decisão.
CAMPOS_CHAVE_ESTADO: tuple[str, ...] = (
    "finalidade",
    "preco_venda_cent",
    "preco_aluguel_cent",
    "condominio_cent",
    "iptu_cent",
    "tipo_imovel_id",
    "area_m2",
    "quartos",
    "banheiros",
    "vagas",
    "uf",
    "cidade",
    "bairro",
)

#: Campos de ``atributos`` que têm coluna própria; o resto vai para ``atributos_json`` (D39, D100).
ATRIBUTOS_COM_COLUNA = frozenset(
    {"condominio_cent", "iptu_cent", "area_m2", "quartos", "banheiros", "vagas", "tipo_imovel"}
)

#: Atualizados no lugar quando a chave de estado não mudou (D99).
CAMPOS_ATUALIZADOS_NO_LUGAR: tuple[str, ...] = (
    "destaque_fonte",
    "destaque_imobiliario",
    "fixado_topo",
    "profissional",
    "preco_anterior_fonte_cent",
    "anunciado_em",
    "localizacao_texto",
    "atributos_json",
)

_UF = re.compile(r"[A-Z]{2}")


class ItemInvalido(ValueError):
    """O item viola uma restrição do modelo; ``motivo`` é um nome curto e estável."""

    def __init__(self, motivo: str) -> None:
        super().__init__(motivo)
        self.motivo = motivo


@dataclass(frozen=True)
class ItemMapeado:
    codigo_na_fonte: str
    link: str
    titulo: str
    imagem: str | None
    coletado_em: str | None
    #: Colunas de ``oferta`` (sem as geradas, sem ``chave_estado`` e sem as de controle);
    #: ``tipo_imovel_id`` já resolvido a partir do slug.
    oferta: dict[str, Any]
    chave_estado: str
    renovado_ha_s: int | None


def chave_estado(oferta: Mapping[str, Any]) -> str:
    """Lista JSON compacta dos 13 campos da D99, em ordem fixa."""
    return json.dumps(
        [oferta[c] for c in CAMPOS_CHAVE_ESTADO], ensure_ascii=False, separators=(",", ":")
    )


def _texto(valor: Any) -> str | None:
    if valor is None:
        return None
    if not isinstance(valor, str):
        raise ItemInvalido("texto_invalido")
    limpo = unicodedata.normalize("NFC", " ".join(valor.split()))
    return limpo or None


def _obrigatorio(valor: Any, motivo: str) -> str:
    if not isinstance(valor, str) or not valor.strip():
        raise ItemInvalido(motivo)
    return valor.strip()


def _inteiro_nao_negativo(valor: Any, motivo: str) -> int | None:
    if valor is None:
        return None
    if isinstance(valor, bool) or not isinstance(valor, int) or valor < 0:
        raise ItemInvalido(motivo)
    return valor


def _booleano(valor: Any, motivo: str) -> int | None:
    if valor is None:
        return None
    if isinstance(valor, bool):
        return int(valor)
    if valor in (0, 1) and isinstance(valor, int):
        return int(valor)
    raise ItemInvalido(motivo)


def _data(valor: Any, motivo: str) -> str | None:
    if valor is None:
        return None
    normal = normaliza_iso_z(valor)
    if normal is None:
        raise ItemInvalido(motivo)
    return normal


def mapear_item(
    item: Mapping[str, Any], *, fonte_slug: str, tipos_imovel: Mapping[str, int]
) -> ItemMapeado:
    """Item da vertical -> linhas de ``anuncio`` e ``oferta``; levanta ``ItemInvalido``.

    ``tipos_imovel`` mapeia o slug da tabela ``tipo_imovel`` para o id (D100, item 3).
    """
    declarada = item.get("fonte")
    if declarada is not None and declarada != fonte_slug:
        raise ItemInvalido("fonte_divergente")
    codigo = item.get("codigo_na_fonte")
    if isinstance(codigo, int) and not isinstance(codigo, bool):
        codigo = str(codigo)
    codigo = _obrigatorio(codigo, "codigo_na_fonte_ausente")
    link = _obrigatorio(item.get("link"), "link_ausente")
    titulo = _obrigatorio(item.get("titulo"), "titulo_ausente")
    imagem = item.get("imagem")
    if imagem is not None and not isinstance(imagem, str):
        raise ItemInvalido("imagem_invalida")

    atributos_brutos = item.get("atributos")
    if atributos_brutos is None:
        atributos_brutos = {}
    if not isinstance(atributos_brutos, Mapping):
        raise ItemInvalido("atributos_invalido")

    finalidade = item.get("finalidade")
    if finalidade not in (None, "venda", "aluguel"):
        raise ItemInvalido("finalidade_invalida")
    preco_venda = _inteiro_nao_negativo(item.get("preco_venda_cent"), "preco_venda_invalido")
    preco_aluguel = _inteiro_nao_negativo(item.get("preco_aluguel_cent"), "preco_aluguel_invalido")
    # CHECK da tabela: o preço de uma finalidade exige essa finalidade (D32).
    if preco_venda is not None and finalidade != "venda":
        raise ItemInvalido("preco_venda_sem_finalidade_venda")
    if preco_aluguel is not None and finalidade != "aluguel":
        raise ItemInvalido("preco_aluguel_sem_finalidade_aluguel")

    uf = _texto(item.get("uf"))
    if uf is not None and not _UF.fullmatch(uf):
        raise ItemInvalido("uf_invalida")

    area = atributos_brutos.get("area_m2")
    if area is not None:
        if isinstance(area, bool) or not isinstance(area, int | float) or area < 0 or area != area:
            raise ItemInvalido("area_invalida")
        area = round(float(area), 2)

    tipo = atributos_brutos.get("tipo_imovel")
    if tipo is not None and not isinstance(tipo, str):
        raise ItemInvalido("tipo_imovel_invalido")
    if tipo is not None and tipo not in tipos_imovel:
        raise ItemInvalido("tipo_imovel_desconhecido")

    extras: dict[str, Any] = {
        k: v for k, v in atributos_brutos.items() if k not in ATRIBUTOS_COM_COLUNA and v is not None
    }
    try:
        atributos_json = (
            json.dumps(extras, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
            if extras
            else None
        )
    except (TypeError, ValueError) as exc:
        raise ItemInvalido("atributos_nao_serializaveis") from exc

    renovado = atributos_brutos.get("renovado_ha_s")
    renovado_ha_s = (
        renovado
        if isinstance(renovado, int) and not isinstance(renovado, bool) and renovado >= 0
        else None
    )

    oferta: dict[str, Any] = {
        "finalidade": finalidade,
        "preco_venda_cent": preco_venda,
        "preco_aluguel_cent": preco_aluguel,
        "condominio_cent": _inteiro_nao_negativo(
            atributos_brutos.get("condominio_cent"), "condominio_invalido"
        ),
        "iptu_cent": _inteiro_nao_negativo(atributos_brutos.get("iptu_cent"), "iptu_invalido"),
        "preco_anterior_fonte_cent": _inteiro_nao_negativo(
            item.get("preco_anterior_fonte_cent"), "preco_anterior_invalido"
        ),
        "tipo_imovel_id": tipos_imovel[tipo] if tipo is not None else None,
        "area_m2": area,
        "quartos": _inteiro_nao_negativo(atributos_brutos.get("quartos"), "quartos_invalido"),
        "banheiros": _inteiro_nao_negativo(atributos_brutos.get("banheiros"), "banheiros_invalido"),
        "vagas": _inteiro_nao_negativo(atributos_brutos.get("vagas"), "vagas_invalido"),
        "uf": uf,
        "cidade": _texto(item.get("cidade")),
        "bairro": _texto(item.get("bairro")),
        "localizacao_texto": _texto(item.get("localizacao_texto")),
        "destaque_fonte": _booleano(item.get("destaque_fonte"), "destaque_fonte_invalido") or 0,
        "destaque_imobiliario": _booleano(
            item.get("destaque_imobiliario"), "destaque_imobiliario_invalido"
        )
        or 0,
        "fixado_topo": _booleano(item.get("fixado_topo"), "fixado_topo_invalido") or 0,
        "profissional": _booleano(item.get("profissional"), "profissional_invalido"),
        "anunciado_em": _data(item.get("anunciado_em"), "anunciado_em_invalido"),
        "atributos_json": atributos_json,
    }
    coletado = item.get("coletado_em")
    coletado_em = _data(coletado, "coletado_em_invalido") if coletado is not None else None
    if coletado_em is not None and not iso_z_valido(coletado_em):  # pragma: no cover - defensivo
        raise ItemInvalido("coletado_em_invalido")
    return ItemMapeado(
        codigo_na_fonte=codigo,
        link=link,
        titulo=titulo,
        imagem=imagem,
        coletado_em=coletado_em,
        oferta=oferta,
        chave_estado=chave_estado(oferta),
        renovado_ha_s=renovado_ha_s,
    )
