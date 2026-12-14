"""Resultado de uma run do pipeline."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Literal

#: Desfecho de uma run (D56, D59, D66).
Outcome = Literal[
    "ok",
    "ok_empty_verified",
    "ok_empty_filtered",
    "partial",
    "failed",
    "skipped_breaker",
    "skipped_budget",
]

#: Por que a run (ou uma busca) parou (D67). ``max_pages`` só aparece com paginação (D81).
StopReason = Literal["completed", "max_pages", "budget", "error", "breaker"]

#: Desfechos de uma run que não chegou a processar nenhuma página (D66).
Pulado = Literal["skipped_breaker", "skipped_budget"]

SAIDA_OK = 0
SAIDA_PARCIAL = 1
SAIDA_FALHA = 2

#: Código de saída por desfecho (D53).
CODIGO_POR_OUTCOME: Mapping[Outcome, int] = {
    "ok": SAIDA_OK,
    "ok_empty_verified": SAIDA_OK,
    "ok_empty_filtered": SAIDA_OK,
    "partial": SAIDA_PARCIAL,
    "failed": SAIDA_FALHA,
    "skipped_breaker": SAIDA_FALHA,
    "skipped_budget": SAIDA_FALHA,
}

#: O que as estatísticas dizem sobre onde fica o estado de saúde com o ``HealthStore`` padrão,
#: em memória (D70, D75). Outro store informa o seu valor (``HealthStore.estado_saude``, D106).
ESTADO_SAUDE = "memoria_do_processo"


@dataclass(frozen=True)
class Requisicao:
    """Uma requisição feita pelo ``Guard`` (nomes da D69, como ``requisicao_log``).

    ``em`` é o instante da requisição em epoch UTC (segundos, D106), o mesmo passado a
    ``HealthStore.registra_requisicao``; ``status_http`` é nulo em erro de rede; ``tipo`` é um
    valor de ``Kind``; ``espera_s`` é o tempo esperado antes da requisição (espaçamento e
    backoff); ``multiplicador`` é o do espaçamento do domínio no momento da requisição.
    ``em`` não sai em ``como_dict`` (os nomes das estatísticas são os da D69).
    """

    url: str
    em: float
    status_http: int | None
    tipo: str
    duracao_ms: int | None
    bytes: int | None
    tentativa: int
    espera_s: float
    multiplicador: float

    def como_dict(self) -> dict[str, Any]:
        return {
            "url": self.url,
            "status_http": self.status_http,
            "tipo": self.tipo,
            "duracao_ms": self.duracao_ms,
            "bytes": self.bytes,
            "tentativa": self.tentativa,
            "espera_s": self.espera_s,
            "multiplicador": self.multiplicador,
        }


@dataclass
class PageResult:
    """O que aconteceu com uma página.

    ``status`` é nulo quando não houve resposta (erro de rede, URL proibida pelo robots.txt);
    ``tipo`` é o ``Kind`` final da página (D69), nulo se ela nem foi buscada.
    """

    url: str
    status: int | None
    itens_brutos: int = 0
    itens: int = 0
    erro: str | None = None
    tipo: str | None = None
    #: Itens descartados por identidade repetida na run (D82).
    duplicados: int = 0


@dataclass
class BuscaResult:
    """Uma busca da run (D80): URL da 1ª página, páginas buscadas e por que parou.

    ``itens`` conta os itens mantidos (depois dos pós-processadores) e ``duplicados`` os
    descartados por identidade repetida (D82) nas páginas desta busca.
    """

    url: str
    paginas: int = 0
    itens: int = 0
    duplicados: int = 0
    stop_reason: StopReason = "completed"

    def como_dict(self) -> dict[str, Any]:
        return {
            "url": self.url,
            "paginas": self.paginas,
            "itens": self.itens,
            "duplicados": self.duplicados,
            "stop_reason": self.stop_reason,
        }


@dataclass
class RunResult:
    """Itens normalizados e as estatísticas/erros da run."""

    itens: list[dict[str, Any]] = field(default_factory=list)
    paginas: list[PageResult] = field(default_factory=list)
    itens_brutos: int = 0
    descartados_por_motivo: dict[str, int] = field(default_factory=dict)
    erros_normalizacao: dict[str, int] = field(default_factory=dict)
    enum_default_por_campo: dict[str, int] = field(default_factory=dict)
    # "<campo>:<problema>" -> ocorrências; só é preenchido quando o Pipeline tem VerticalSpec.
    erros_schema: dict[str, int] = field(default_factory=dict)
    total_anunciado: int | None = None
    page_size: int | None = None
    erros: list[str] = field(default_factory=list)
    #: Por que a run parou (D67).
    stop_reason: StopReason = "completed"
    #: Preenchido quando a run parou antes de processar qualquer página (D66).
    pulado: Pulado | None = None
    #: Requisições http(s) feitas pelo ``Guard``, na ordem (D69). ``file://`` não entra (D68).
    requisicoes: list[Requisicao] = field(default_factory=list)
    #: Avisos que não mudam o desfecho nem o código de saída (D66), por nome.
    avisos: dict[str, int] = field(default_factory=dict)
    #: Estado do disjuntor da fonte ao fim da run (D69); nulo sem ``Guard``.
    disjuntor: dict[str, Any] | None = None
    #: Multiplicador do espaçamento por domínio ao fim da run.
    espacamento: dict[str, float] = field(default_factory=dict)
    #: Uso e limites do orçamento; nulo sem ``Guard``.
    orcamento: dict[str, Any] | None = None
    #: Itens descartados por identidade já vista na run (``identity`` da spec, D82).
    duplicados: int = 0
    #: Buscas montadas pelo bloco ``search`` (D80); vazia com ``--url``.
    buscas: list[BuscaResult] = field(default_factory=list)
    #: Ids do aviso ``itens_ubiquos`` (D89), na ordem em que foram achados; só em buscas.
    itens_ubiquos: list[Any] = field(default_factory=list)
    #: ``robots_policy`` da spec rodada (preenchido pelo ``Pipeline``); sai nas estatísticas.
    robots_policy: str = "strict"
    #: Onde fica o estado de saúde: o ``estado_saude`` do ``HealthStore`` do ``Guard``
    #: (preenchido pelo ``Pipeline``; sem ``Guard``, o padrão em memória). D75, D106.
    estado_saude: str = ESTADO_SAUDE

    @property
    def n_paginas(self) -> int:
        return len(self.paginas)

    @property
    def status_http(self) -> dict[str, int | None]:
        """Status HTTP por URL de página."""
        return {p.url: p.status for p in self.paginas}

    @property
    def ok(self) -> bool:
        """Verdadeiro se nenhuma página falhou."""
        return not self.erros

    @property
    def falhas_por_tipo(self) -> dict[str, int]:
        """Requisições que não deram ``ok``, por tipo (inclui as retentadas)."""
        contagem: dict[str, int] = {}
        for r in self.requisicoes:
            if r.tipo != "ok":
                contagem[r.tipo] = contagem.get(r.tipo, 0) + 1
        return contagem

    @property
    def outcome(self) -> Outcome:
        """Desfecho da run (D56, D59, D60, D66); zero itens só é sucesso se confirmado.

        - ``skipped_breaker``/``skipped_budget``: a run parou antes da primeira página;
        - ``ok``: há itens e nenhum erro;
        - ``partial``: há itens, mas houve erro (página, orçamento ou pós-processador);
        - ``ok_empty_verified``: zero itens, nenhum erro e ``total_anunciado == 0``;
        - ``ok_empty_filtered``: zero itens, nenhum erro, e os itens extraídos foram todos
          descartados por pós-processadores com ``Descartar`` (filtro da vertical, D59);
        - ``failed``: zero itens e houve erro, ou zero itens sem total 0 declarado (S2-5).
        """
        if self.pulado is not None:
            return self.pulado
        if self.itens:
            return "partial" if self.erros else "ok"
        if self.erros:
            return "failed"
        if self.total_anunciado == 0:
            return "ok_empty_verified"
        if self.descartados_pos > 0:
            return "ok_empty_filtered"
        return "failed"

    @property
    def descartados_pos(self) -> int:
        """Itens descartados de propósito por pós-processadores (``pos:<motivo>``)."""
        return sum(n for k, n in self.descartados_por_motivo.items() if k.startswith("pos:"))

    def estatisticas(self, *, fonte: str, vertical: str, bruto: bool = False) -> dict[str, Any]:
        """Objeto de estatísticas da run (D63, D69, D75): a linha emitida no stderr pelo CLI.

        ``codigo_saida`` é o código do CLI para o desfecho (D53).
        """
        return {
            "tipo": "estatisticas",
            "fonte": fonte,
            "vertical": vertical,
            "bruto": bruto,
            "outcome": self.outcome,
            "codigo_saida": CODIGO_POR_OUTCOME[self.outcome],
            "stop_reason": self.stop_reason,
            "robots_policy": self.robots_policy,
            "estado_saude": self.estado_saude,
            "n_paginas": self.n_paginas,
            "paginas": [
                {
                    "url": p.url,
                    "status": p.status,
                    "itens_brutos": p.itens_brutos,
                    "itens": p.itens,
                    "erro": p.erro,
                    "tipo": p.tipo,
                    "duplicados": p.duplicados,
                }
                for p in self.paginas
            ],
            "buscas": [b.como_dict() for b in self.buscas],
            "itens_brutos": self.itens_brutos,
            "itens": len(self.itens),
            "duplicados": self.duplicados,
            "total_anunciado": self.total_anunciado,
            "page_size": self.page_size,
            "descartados_por_motivo": self.descartados_por_motivo,
            "erros_normalizacao": self.erros_normalizacao,
            "enum_default_por_campo": self.enum_default_por_campo,
            "erros_schema": self.erros_schema,
            "avisos": self.avisos,
            "itens_ubiquos": self.itens_ubiquos,
            "falhas_por_tipo": self.falhas_por_tipo,
            "requisicoes": [r.como_dict() for r in self.requisicoes],
            "disjuntor": self.disjuntor,
            "espacamento": self.espacamento,
            "orcamento": self.orcamento,
            "erros": self.erros,
        }
