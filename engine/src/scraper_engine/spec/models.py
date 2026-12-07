"""Modelos Pydantic da spec de uma fonte e a carga do YAML.

Chaves desconhecidas são rejeitadas, exceto as que começam com ``x-`` (extensões
reservadas a camadas superiores), que são aceitas e ignoradas.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    field_validator,
    model_validator,
)

from scraper_engine.errors import SpecError


class _SpecModel(BaseModel):
    """Base: proíbe chaves extras, mas descarta as extensões ``x-*``."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    @model_validator(mode="before")
    @classmethod
    def _descarta_extensoes(cls, data: Any) -> Any:
        if isinstance(data, dict):
            return {
                k: v for k, v in data.items() if not (isinstance(k, str) and k.startswith("x-"))
            }
        return data


class FieldSpec(_SpecModel):
    """Um campo do item: caminho no item bruto e cadeia de normalizadores."""

    path: str
    parse: list[str] = Field(default_factory=list)


class AttrMap(_SpecModel):
    """Como um atributo nomeado vira um campo do item."""

    field: str
    parse: list[str] = Field(default_factory=list)
    raw_field: str | None = None
    # valor do enum -> trechos que o texto da fonte pode conter (primeiro que casar vence).
    enum: dict[str, list[str]] | None = None
    enum_default: str | None = None


class AttributesSpec(_SpecModel):
    """Lista de pares nome/valor do item bruto mapeada para campos."""

    from_: str = Field(alias="from")
    name_key: str
    value_key: str
    map: dict[str, AttrMap]


class ExtractSpec(_SpecModel):
    """Como extrair os itens brutos de uma página."""

    type: Literal["rsc_json"]
    items_key: str
    require: list[str] = Field(default_factory=list)
    total_key: str | None = None
    page_size_key: str | None = None


class RateLimitSpec(_SpecModel):
    """Espaçamento por domínio e orçamento (S2, seções 4.1 e 4.4; valores iniciais da D35)."""

    min_delay_s: float = Field(default=7.0, ge=1)
    jitter_s: float = Field(default=4.0, ge=0)
    max_delay_s: float = Field(default=120.0, gt=0)
    on_throttle: float = Field(default=2.0, gt=1)
    on_slow: float = Field(default=1.5, gt=1)
    slow_after_s: float = Field(default=8.0, gt=0)
    max_multiplier: float = Field(default=8.0, ge=1)
    decay: float = Field(default=0.8, gt=0, lt=1)
    decay_after: int = Field(default=2, ge=1)
    max_requests_per_run: int = Field(default=12, ge=1)
    max_requests_per_hour: int = Field(default=90, ge=1)
    max_run_s: float = Field(default=300.0, gt=0)

    @model_validator(mode="after")
    def _teto_acima_do_piso(self) -> RateLimitSpec:
        if self.max_delay_s < self.min_delay_s:
            raise ValueError("max_delay_s deve ser >= min_delay_s")
        return self


class RetriesSpec(_SpecModel):
    """Retentativas por tipo de falha (S2, seção 3). ``blocked``, ``layout_broken``,
    ``client_error`` e ``unexpected_redirect`` nunca são retentados (chave recusada)."""

    network: int = Field(default=2, ge=0)
    rate_limited: int = Field(default=2, ge=0)
    server_error: int = Field(default=2, ge=0)
    payload_missing: int = Field(default=1, ge=0)


class RetrySpec(_SpecModel):
    """Retry com backoff de jitter total (S2, seções 4.2 e 4.3)."""

    retries: RetriesSpec = Field(default_factory=RetriesSpec)
    backoff_base_s: float = Field(default=5.0, gt=0)
    backoff_cap_s: float = Field(default=60.0, gt=0)
    max_wait_in_run_s: float = Field(default=120.0, ge=0)


class ThresholdsSpec(_SpecModel):
    """Falhas por tipo que abrem o disjuntor (S2, seção 5.1; D35)."""

    blocked: int = Field(default=2, ge=1)
    rate_limited: int = Field(default=3, ge=1)
    network: int = Field(default=5, ge=1)
    server_error: int = Field(default=4, ge=1)
    layout_broken: int = Field(default=2, ge=1)
    unexpected_redirect: int = Field(default=2, ge=1)
    payload_missing: int = Field(default=3, ge=1)


class BreakerSpec(_SpecModel):
    """Disjuntor por fonte (S2, seção 5.1). Só uma sonda na meia-abertura é suportada."""

    thresholds: ThresholdsSpec = Field(default_factory=ThresholdsSpec)
    open_base_s: float = Field(default=1800.0, gt=0)
    open_cap_s: float = Field(default=21600.0, gt=0)
    probe_requests: Literal[1] = 1

    @model_validator(mode="after")
    def _teto_acima_da_base(self) -> BreakerSpec:
        if self.open_cap_s < self.open_base_s:
            raise ValueError("open_cap_s deve ser >= open_base_s")
        return self


class GuardsSpec(_SpecModel):
    """Guardas de conteúdo e de destino (S2, seção 3). Sem padrões de fonte no engine (D65):
    marcadores, hosts e prefixos vazios e ``min_bytes`` 0 desligam a verificação."""

    block_markers: list[str] = Field(default_factory=list)
    allowed_hosts: list[str] = Field(default_factory=list)
    allowed_path_prefixes: list[str] = Field(default_factory=list)
    min_bytes: int = Field(default=0, ge=0)


class FetchSpec(_SpecModel):
    """Bloco ``fetch`` (D65, S2 seção 7): padrões no engine; a spec só sobrescreve."""

    impersonate: str = "chrome110"
    timeout_s: float = Field(default=30.0, gt=0)
    rate_limit: RateLimitSpec = Field(default_factory=RateLimitSpec)
    retry: RetrySpec = Field(default_factory=RetrySpec)
    breaker: BreakerSpec = Field(default_factory=BreakerSpec)
    guards: GuardsSpec = Field(default_factory=GuardsSpec)

    @field_validator("impersonate")
    @classmethod
    def _perfil_conhecido(cls, valor: str) -> str:
        from curl_cffi.requests import BrowserType

        if valor not in {b.value for b in BrowserType}:
            raise ValueError(f"perfil de impersonate desconhecido pelo curl_cffi: {valor!r}")
        return valor


class ExpectSpec(_SpecModel):
    """Bloco ``expect`` (D65): limites de conteúdo do S2 (seção 6).

    ``min_items`` desligado por padrão (o valor 20 do S2 é da fonte, não do engine).
    """

    min_items: int | None = Field(default=None, ge=0)
    min_valid_ratio: float = Field(default=0.5, ge=0, le=1)
    on_empty: Literal["error_unless_total_zero"] = "error_unless_total_zero"


class SourceSpec(_SpecModel):
    """Spec completa de uma fonte."""

    source: str
    name: str | None = None
    base_url: str | None = None
    vertical: str
    robots_policy: Literal["strict", "ignore"] = "strict"
    last_verified: date | None = None
    fetch: FetchSpec = Field(default_factory=FetchSpec)
    extract: ExtractSpec
    expect: ExpectSpec = Field(default_factory=ExpectSpec)
    fields: dict[str, FieldSpec]
    attributes: AttributesSpec | None = None


def formata_erros_validacao(exc: ValidationError) -> str:
    """Lista os erros do Pydantic, um por linha, com o caminho da chave."""
    return "\n".join(
        f"  - {'.'.join(str(p) for p in e['loc']) or '<raiz>'}: {e['msg']}"
        for e in exc.errors(include_url=False)
    )


def le_yaml(path: str | Path, rotulo: str = "spec") -> tuple[Any, str]:
    """Lê ``path`` com ``yaml.safe_load``; devolve (dados, origem). Erros viram ``SpecError``."""
    caminho = Path(path)
    try:
        data = yaml.safe_load(caminho.read_text(encoding="utf-8"))
    except OSError as exc:
        raise SpecError(f"{caminho}: não foi possível ler a {rotulo} ({exc})") from exc
    except yaml.YAMLError as exc:
        raise SpecError(f"{caminho}: YAML malformado ({exc})") from exc
    return data, str(caminho)


def parse_spec(data: Any, origem: str = "<memória>") -> SourceSpec:
    """Valida um dicionário (já lido do YAML) como ``SourceSpec``."""
    if not isinstance(data, dict):
        raise SpecError(f"{origem}: a spec deve ser um mapeamento YAML na raiz")
    try:
        return SourceSpec.model_validate(data)
    except ValidationError as exc:
        raise SpecError(f"{origem}: spec inválida\n" + formata_erros_validacao(exc)) from exc


def load_spec(path: str | Path) -> SourceSpec:
    """Lê e valida o YAML de ``path`` (``yaml.safe_load``); erro claro se inválido."""
    data, origem = le_yaml(path, "spec")
    return parse_spec(data, origem)
