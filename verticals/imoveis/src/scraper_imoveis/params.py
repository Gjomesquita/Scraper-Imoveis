"""Parâmetros de busca da vertical de imóveis (D77): um objeto validado por ``ParamsImoveis``.

O engine valida ``--params`` com este modelo antes de montar as URLs pelo bloco ``search`` da
spec (D78, ``VerticalRegistrada.modelo_params``). O resultado (``model_dump(mode="json",
exclude_none=True)``) alimenta o ``search`` da spec e os pós-processadores
(``ContextoPos.params``). Os nomes dos campos são os usados nos marcadores ``{parametro}`` da
spec; os termos da fonte (``imoveis/venda``, ``estado-sp``, ``ps``, ``pe``, ``o``) ficam só na
spec (D78).

A URL leva finalidade, tipo (D79), cidade com a UF (D121 item 1) e faixa de preço; ``bairros``,
``quartos_min``, ``area_min_m2`` e ``vagas_min`` são filtros depois da extração
(``postprocess.py``). ``cidades`` (D120 item 1) é a lista obrigatória de municípios, cada um com
a sua UF, de qualquer UF: cada cidade vai para a URL (uma busca por tipo e cidade,
``params_da_busca``, D121 item 1) e o par (UF, cidade) também é filtrado depois da extração,
como garantia (D120 item 2). A cidade precisa existir naquela UF na tabela de municípios do IBGE
e é guardada com o nome oficial da tabela (D121 item 5). Pedir ``comercial`` é erro de uso
(D79, D92) e ``outro`` também (D85). ``terreno`` é aceito só com ``finalidade: venda`` (D92:
terreno é sempre venda).

Dicas de interface (D114 item 3)
--------------------------------

O ``model_json_schema()`` deste modelo é o que ``GET /verticais/imoveis/schema`` devolve (D112
item 5), e o front gera o formulário a partir dele sem conhecer imóveis (D2). As dicas não mudam
a validação: o servidor continua recusando com 422 o que este modelo recusa. Formato:

- **rótulos:** o ``title`` padrão do JSON Schema, em português, no modelo e em cada propriedade;
- **``x-ui``** (objeto opcional em cada propriedade), com as chaves, todas opcionais:

  - ``opcoes``: lista de ``{"valor": ..., "rotulo": str}``, na ordem de exibição, com
    ``"so_com": {propriedade: valor}`` opcional. É a lista que a interface oferece e prevalece
    sobre o ``enum`` do schema (o schema pode descrever valores que a busca recusa, como
    ``comercial``). Em propriedade ``array``, escolha múltipla; nas demais, escolha simples.
    Opção com ``so_com`` só vale quando cada propriedade citada tem o valor dado; a interface
    a mostra sempre e, ao marcá-la, ajusta as propriedades citadas (D119 item 4);
  - ``unidade``: só ``"centavos"`` por ora: o valor é inteiro em centavos; a interface mostra e
    recebe reais e envia ``reais × 100``;
  - ``widget``: só ``"municipio"`` por ora: escolha de município do Brasil. Numa propriedade
    simples, filtrada pela UF da propriedade nomeada em ``uf_campo`` (D116); numa propriedade
    ``array`` de objetos ``{uf, nome}``, sem ``uf_campo``, escolha múltipla de municípios de
    qualquer UF, com uma UF auxiliar do próprio widget que não é enviada (D120 item 6). Sem
    ``widget``, a interface escolhe pelo tipo do schema e por ``opcoes``.

Exemplo (propriedade ``tipos``)::

    "x-ui": {"opcoes": [{"valor": "apartamento", "rotulo": "Apartamento"},
                        {"valor": "casa", "rotulo": "Casa"},
                        {"valor": "terreno", "rotulo": "Terreno",
                         "so_com": {"finalidade": "venda"}}]}
"""

from __future__ import annotations

import json
import re
import unicodedata
from collections.abc import Mapping
from functools import cache
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    JsonValue,
    StringConstraints,
    field_validator,
    model_validator,
)
from pydantic.json_schema import JsonDict

from scraper_imoveis.postprocess import normalizar_nome

#: Valores de ``finalidade``: os mesmos do item (D32). Na interface, ``venda`` pode ser "Compra".
Finalidade = Literal["venda", "aluguel"]

#: Valores de ``tipo_imovel`` (D37, enum do ``vertical.yaml``).
TipoImovel = Literal["apartamento", "casa", "terreno", "comercial", "outro"]

#: Tipos aceitos na busca (D79, D85, D92): os que têm caminho verificado na fonte.
TIPOS_ACEITOS: tuple[str, ...] = ("apartamento", "casa", "terreno")

#: Tipos recusados: comércio fica de fora até decisão nova (D79, D92).
TIPOS_RECUSADOS: tuple[str, ...] = ("comercial",)

#: Tipos que só existem em uma finalidade (D92: terreno é sempre venda).
FINALIDADE_DO_TIPO: dict[str, str] = {"terreno": "venda"}

#: As 27 UFs do Brasil (D23, D85).
UFS: frozenset[str] = frozenset(
    "AC AL AM AP BA CE DF ES GO MA MG MS MT PA PB PE PI PR RJ RN RO RR RS SC SE SP TO".split()
)

_UF = re.compile(r"^[A-Z]{2}$")

Nome = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Centavos = Annotated[int, Field(ge=0, strict=True)]
Contagem = Annotated[int, Field(ge=0, strict=True)]

#: Rótulos na interface (D114 item 3). D77: ``venda`` aparece como "Compra".
ROTULO_FINALIDADE: dict[str, str] = {"venda": "Compra", "aluguel": "Aluguel"}
ROTULO_TIPO: dict[str, str] = {"apartamento": "Apartamento", "casa": "Casa", "terreno": "Terreno"}


def _opcao(valor: str, rotulo: str, so_com: dict[str, str] | None = None) -> JsonValue:
    opcao: JsonDict = {"valor": valor, "rotulo": rotulo}
    if so_com:
        opcao["so_com"] = dict(so_com)
    return opcao


def _ui(**dicas: JsonValue) -> JsonDict:
    """``json_schema_extra`` de uma propriedade: as dicas em ``x-ui`` (formato no docstring)."""
    return {"x-ui": dicas}


#: Só os tipos aceitos (D79, D85, D92), com a finalidade obrigatória de cada um (D92).
_OPCOES_TIPOS: list[JsonValue] = [
    _opcao(
        t,
        ROTULO_TIPO[t],
        {"finalidade": FINALIDADE_DO_TIPO[t]} if t in FINALIDADE_DO_TIPO else None,
    )
    for t in TIPOS_ACEITOS
]
_OPCOES_FINALIDADE: list[JsonValue] = [_opcao(f, r) for f, r in ROTULO_FINALIDADE.items()]
_CENTAVOS = _ui(unidade="centavos")


def _valida_uf(valor: object) -> object:
    """D77/D23: duas letras; guardada em maiúsculas, como a coluna ``uf`` (dicionário)."""
    if not isinstance(valor, str):
        return valor
    uf = valor.strip().upper()
    if not _UF.match(uf):
        raise ValueError(f"uf deve ter duas letras (ex.: SP), recebeu {valor!r}")
    if uf not in UFS:
        raise ValueError(f"uf {uf!r} não é uma das 27 UFs do Brasil")
    return uf


#: Cópia da tabela de municípios do front (``web/src/geo/dados/municipios.json``), só nome e UF
#: (D121 item 5); um teste garante que as duas continuam iguais.
ARQUIVO_MUNICIPIOS = Path(__file__).with_name("dados") / "municipios.json"


@cache
def municipios() -> dict[tuple[str, str], str]:
    """(UF, nome normalizado) -> nome oficial, da tabela de municípios do IBGE (D121 item 5)."""
    linhas = json.loads(ARQUIVO_MUNICIPIOS.read_text(encoding="utf-8"))
    return {(str(uf), normalizar_nome(str(nome))): str(nome) for nome, uf in linhas}


def nome_oficial(uf: str, nome: str) -> str | None:
    """Nome oficial do município ``nome`` na ``uf`` (comparação pelo nome normalizado,
    ``normalizar_nome``); ``None`` se ele não existe naquela UF na tabela (D121 item 5)."""
    return municipios().get((uf, normalizar_nome(nome)))


def trecho_da_cidade(nome: str) -> str:
    """Trecho da cidade na URL (D121 item 1): sem acento, minúsculas, o que não for letra ou
    dígito vira hífen, sem hífens repetidos nem nas pontas.

    ``"São Bento do Sapucaí"`` -> ``"sao-bento-do-sapucai"``; ``"Olho d'Água"`` ->
    ``"olho-d-agua"``.
    """
    decomposto = unicodedata.normalize("NFKD", nome)
    sem_acento = "".join(c for c in decomposto if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", "-", sem_acento.lower()).strip("-")


class Cidade(BaseModel):
    """Um município da busca com a sua UF (D120 item 1). Chaves desconhecidas são erro.

    O nome tem de existir naquela UF na tabela de municípios do IBGE (comparação pelo nome
    normalizado) e é trocado pelo nome oficial da tabela (D121 item 5).
    """

    model_config = ConfigDict(extra="forbid", title="Cidade")

    uf: str = Field(title="UF")
    nome: Nome = Field(title="Município")

    @field_validator("uf", mode="before")
    @classmethod
    def _uf_duas_letras(cls, valor: object) -> object:
        return _valida_uf(valor)

    @model_validator(mode="after")
    def _municipio_do_ibge(self) -> Cidade:
        oficial = nome_oficial(self.uf, self.nome)
        if oficial is None:
            raise ValueError(
                f"cidade {self.nome!r} não existe em {self.uf} na tabela de municípios do IBGE"
            )
        self.nome = oficial
        return self


class ParamsImoveis(BaseModel):
    """Objeto de parâmetros de uma busca de imóveis (D77). Chaves desconhecidas são erro."""

    model_config = ConfigDict(extra="forbid", title="Parâmetros da busca de imóveis")

    finalidade: Finalidade = Field(
        title="Finalidade", json_schema_extra=_ui(opcoes=_OPCOES_FINALIDADE)
    )
    tipos: list[TipoImovel] = Field(
        default_factory=list,
        title="Tipos de imóvel",
        json_schema_extra=_ui(opcoes=_OPCOES_TIPOS),
    )
    #: D120 item 1: municípios de qualquer UF, ao menos um; a oferta passa se o par (UF,
    #: cidade normalizada) dela está na lista (D120 item 2).
    cidades: list[Cidade] = Field(
        min_length=1,
        title="Cidades",
        json_schema_extra=_ui(widget="municipio"),
    )
    bairros: list[Nome] = Field(default_factory=list, title="Bairros")
    preco_min_cent: Centavos | None = Field(
        default=None, title="Preço mínimo", json_schema_extra=_CENTAVOS
    )
    preco_max_cent: Centavos | None = Field(
        default=None, title="Preço máximo", json_schema_extra=_CENTAVOS
    )
    quartos_min: Contagem | None = Field(default=None, title="Quartos (mínimo)")
    area_min_m2: Annotated[float, Field(ge=0, strict=True, allow_inf_nan=False)] | None = Field(
        default=None, title="Área mínima (m²)"
    )
    vagas_min: Contagem | None = Field(default=None, title="Vagas (mínimo)")

    @field_validator("cidades")
    @classmethod
    def _cidades_sem_repeticao(cls, cidades: list[Cidade]) -> list[Cidade]:
        """D120 item 1: o mesmo par (UF, nome normalizado) não se repete."""
        vistos: set[tuple[str, str]] = set()
        for c in cidades:
            par = (c.uf, normalizar_nome(c.nome))
            if par in vistos:
                raise ValueError(f"cidade repetida: {c.nome} ({c.uf})")
            vistos.add(par)
        return cidades

    @field_validator("tipos")
    @classmethod
    def _so_tipos_com_busca(cls, tipos: list[str]) -> list[str]:
        aceitos = ", ".join(TIPOS_ACEITOS)
        recusados = [t for t in TIPOS_RECUSADOS if t in tipos]
        if recusados:
            raise ValueError(
                f"tipo {', '.join(recusados)} ainda não é aceito na busca: comércio fica de "
                f"fora até decisão nova (D79, D92); use {aceitos}"
            )
        outros = [t for t in tipos if t not in TIPOS_ACEITOS]
        if outros:
            raise ValueError(f"tipo {', '.join(outros)} não tem busca própria (D85); use {aceitos}")
        return tipos

    @model_validator(mode="after")
    def _tipo_da_finalidade(self) -> ParamsImoveis:
        """D92: tipo que só existe numa finalidade (terreno é venda) não combina com a outra."""
        for tipo in self.tipos:
            so = FINALIDADE_DO_TIPO.get(tipo)
            if so is not None and so != self.finalidade:
                raise ValueError(
                    f"tipo {tipo} só existe com finalidade {so} (D92), recebeu {self.finalidade}"
                )
        return self

    @model_validator(mode="after")
    def _faixa_de_preco(self) -> ParamsImoveis:
        mn, mx = self.preco_min_cent, self.preco_max_cent
        if mn is not None and mx is not None and mn > mx:
            raise ValueError(f"preco_min_cent ({mn}) maior que preco_max_cent ({mx})")
        return self


def params_da_busca(params: Mapping[str, Any]) -> dict[str, Any]:
    """Parâmetros validados -> parâmetros das URLs (D120 item 3, D121 itens 1 e 2).

    Acrescenta ``locais``: um objeto ``{"uf", "cidade"}`` por cidade de ``cidades``, na ordem
    dada, com a UF como está e o trecho da cidade na URL (``trecho_da_cidade``). A spec da OLX
    faz uma busca por tipo e cidade (``expand: [tipos, locais]``, ``expand_objects``).
    """
    locais = [
        {"uf": str(c["uf"]), "cidade": trecho_da_cidade(str(c["nome"]))}
        for c in params.get("cidades", [])
    ]
    return {**params, "locais": locais}
