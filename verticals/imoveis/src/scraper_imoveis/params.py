"""Parâmetros de busca da vertical de imóveis (D77): um objeto validado por ``ParamsImoveis``.

O engine valida ``--params`` com este modelo antes de montar as URLs pelo bloco ``search`` da
spec (D78, ``VerticalRegistrada.modelo_params``). O resultado (``model_dump(mode="json",
exclude_none=True)``) alimenta o ``search`` da spec e os pós-processadores
(``ContextoPos.params``). Os nomes dos campos são os usados nos marcadores ``{parametro}`` da
spec; os termos da fonte (``imoveis/venda``, ``estado-sp``, ``ps``, ``pe``, ``o``) ficam só na
spec (D78).

Na S5b (D79) a URL leva finalidade, tipo (apartamento e casa), UF e faixa de preço; ``cidade``,
``bairros``, ``quartos_min``, ``area_min_m2`` e ``vagas_min`` são filtros depois da extração
(``postprocess.py``). Pedir ``terreno`` ou ``comercial`` é erro de uso (D79).
"""

from __future__ import annotations

import re
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

#: Valores de ``finalidade``: os mesmos do item (D32). Na interface, ``venda`` pode ser "Compra".
Finalidade = Literal["venda", "aluguel"]

#: Valores de ``tipo_imovel`` (D37, enum do ``vertical.yaml``).
TipoImovel = Literal["apartamento", "casa", "terreno", "comercial", "outro"]

#: Tipos aceitos na busca (D79, D85): só os que têm caminho verificado na fonte.
TIPOS_ACEITOS: tuple[str, ...] = ("apartamento", "casa")

#: Tipos recusados na S5b: categorias irmãs da OLX com payload não verificado (D79, S1 2.4).
TIPOS_RECUSADOS: tuple[str, ...] = ("terreno", "comercial")

#: As 27 UFs do Brasil (D23, D85).
UFS: frozenset[str] = frozenset(
    "AC AL AM AP BA CE DF ES GO MA MG MS MT PA PB PE PI PR RJ RN RO RR RS SC SE SP TO".split()
)

_UF = re.compile(r"^[A-Z]{2}$")

Nome = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Centavos = Annotated[int, Field(ge=0, strict=True)]
Contagem = Annotated[int, Field(ge=0, strict=True)]


class ParamsImoveis(BaseModel):
    """Objeto de parâmetros de uma busca de imóveis (D77). Chaves desconhecidas são erro."""

    model_config = ConfigDict(extra="forbid")

    finalidade: Finalidade
    uf: str
    tipos: list[TipoImovel] = Field(default_factory=list)
    cidade: Nome | None = None
    bairros: list[Nome] = Field(default_factory=list)
    preco_min_cent: Centavos | None = None
    preco_max_cent: Centavos | None = None
    quartos_min: Contagem | None = None
    area_min_m2: Annotated[float, Field(ge=0, strict=True, allow_inf_nan=False)] | None = None
    vagas_min: Contagem | None = None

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
    def _sem_terreno_nem_comercial(cls, tipos: list[str]) -> list[str]:
        recusados = [t for t in TIPOS_RECUSADOS if t in tipos]
        if recusados:
            raise ValueError(
                f"tipo {', '.join(recusados)} ainda não é aceito na busca: a categoria da "
                "fonte não foi verificada (D79); use apartamento ou casa"
            )
        outros = [t for t in tipos if t not in TIPOS_ACEITOS]
        if outros:
            raise ValueError(
                f"tipo {', '.join(outros)} não tem busca própria (D85); use apartamento ou casa"
            )
        return tipos

    @model_validator(mode="after")
    def _faixa_de_preco(self) -> ParamsImoveis:
        mn, mx = self.preco_min_cent, self.preco_max_cent
        if mn is not None and mx is not None and mn > mx:
            raise ValueError(f"preco_min_cent ({mn}) maior que preco_max_cent ({mx})")
        return self
