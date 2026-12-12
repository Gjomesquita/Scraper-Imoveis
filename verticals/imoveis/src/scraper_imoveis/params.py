"""Parâmetros de busca da vertical de imóveis (D77): um objeto validado por ``ParamsImoveis``.

O engine valida ``--params`` com este modelo antes de montar as URLs pelo bloco ``search`` da
spec (D78, ``VerticalRegistrada.modelo_params``). O resultado (``model_dump(mode="json",
exclude_none=True)``) alimenta o ``search`` da spec e os pós-processadores
(``ContextoPos.params``). Os nomes dos campos são os usados nos marcadores ``{parametro}`` da
spec; os termos da fonte (``imoveis/venda``, ``estado-sp``, ``ps``, ``pe``, ``o``) ficam só na
spec (D78).

Na S5b (D79) a URL leva finalidade, tipo (apartamento e casa), UF e faixa de preço; ``cidades``
(D119: lista de municípios da UF), ``bairros``, ``quartos_min``, ``area_min_m2`` e ``vagas_min``
são filtros depois da extração (``postprocess.py``). Pedir ``comercial`` é erro de uso (D79,
D92) e ``outro`` também (D85). ``terreno`` é aceito só com ``finalidade: venda`` (D92: terreno
é sempre venda).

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
  - ``widget``: só ``"municipio"`` por ora: escolha de município do Brasil, filtrada pela UF
    da propriedade nomeada em ``uf_campo``; em propriedade ``array``, escolha múltipla (D119
    item 3). Sem ``widget``, a interface escolhe pelo tipo do schema e por ``opcoes``.

Exemplo (propriedade ``tipos``)::

    "x-ui": {"opcoes": [{"valor": "apartamento", "rotulo": "Apartamento"},
                        {"valor": "casa", "rotulo": "Casa"},
                        {"valor": "terreno", "rotulo": "Terreno",
                         "so_com": {"finalidade": "venda"}}]}
"""

from __future__ import annotations

import re
from typing import Annotated, Literal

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
_OPCOES_UF: list[JsonValue] = [_opcao(uf, uf) for uf in sorted(UFS)]
_CENTAVOS = _ui(unidade="centavos")


class ParamsImoveis(BaseModel):
    """Objeto de parâmetros de uma busca de imóveis (D77). Chaves desconhecidas são erro."""

    model_config = ConfigDict(extra="forbid", title="Parâmetros da busca de imóveis")

    finalidade: Finalidade = Field(
        title="Finalidade", json_schema_extra=_ui(opcoes=_OPCOES_FINALIDADE)
    )
    uf: str = Field(title="UF", json_schema_extra=_ui(opcoes=_OPCOES_UF))
    tipos: list[TipoImovel] = Field(
        default_factory=list,
        title="Tipos de imóvel",
        json_schema_extra=_ui(opcoes=_OPCOES_TIPOS),
    )
    #: D119: municípios da UF; a oferta passa se a cidade dela, normalizada, está na lista (D50).
    cidades: list[Nome] = Field(
        default_factory=list,
        title="Cidades",
        json_schema_extra=_ui(widget="municipio", uf_campo="uf"),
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

    @field_validator("uf", mode="before")
    @classmethod
    def _uf_duas_letras(cls, valor: object) -> object:
        """D77/D23: duas letras; guardada em maiúsculas, como a coluna ``uf`` (dicionário)."""
        if not isinstance(valor, str):
            return valor
        uf = valor.strip().upper()
        if not _UF.match(uf):
            raise ValueError(f"uf deve ter duas letras (ex.: SP), recebeu {valor!r}")
        if uf not in UFS:
            raise ValueError(f"uf {uf!r} não é uma das 27 UFs do Brasil")
        return uf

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
