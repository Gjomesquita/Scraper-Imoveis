"""Modelos Pydantic da spec de uma fonte e a carga do YAML.

Chaves desconhecidas são rejeitadas, exceto as que começam com ``x-`` (extensões
reservadas a camadas superiores), que são aceitas e ignoradas.
"""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path
from typing import Any, Literal
from urllib.parse import quote, urlsplit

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


#: Operadores de uma condição de ``exclude`` (D87); exatamente um por condição.
OPERADORES_EXCLUSAO = ("exists", "equals", "in")


class CondicaoSpec(_SpecModel):
    """Condição de ``exclude`` (D87), avaliada no item bruto.

    O valor examinado vem de ``path`` (caminho pontilhado no item) **ou** de um par
    nome/valor numa lista, como em ``attributes``: ``from`` (a lista), ``name_key``,
    ``value_key`` e ``name`` (o nome procurado); vale o ``value_key`` de cada elemento cujo
    ``name_key`` é ``name``. Sobre ele, um operador:

    - ``exists: true|false``: o valor está presente (não nulo nem vazio, como no ``require``);
    - ``equals: <valor>``: igual ao valor dado;
    - ``in: [<valores>]``: igual a algum dos valores.

    Com ``path`` o operador é obrigatório; no par, o padrão é ``exists: true`` (o par está na
    lista com valor). No par, basta um elemento satisfazer o operador.
    """

    path: str | None = None
    from_: str | None = Field(default=None, alias="from")
    name_key: str | None = None
    value_key: str | None = None
    name: str | None = None
    exists: bool | None = None
    equals: Any = None
    in_: list[Any] | None = Field(default=None, alias="in")

    def operador(self) -> tuple[str, Any]:
        """(nome, operando) do operador declarado; no par sem operador, ``("exists", True)``."""
        dados = {"exists": self.exists, "equals": self.equals, "in": self.in_}
        for nome in OPERADORES_EXCLUSAO:
            campo = "in_" if nome == "in" else nome
            if campo in self.model_fields_set:
                return nome, dados[nome]
        return "exists", True

    @property
    def em_par(self) -> bool:
        return self.from_ is not None

    @model_validator(mode="after")
    def _forma(self) -> CondicaoSpec:
        par = (self.from_, self.name_key, self.value_key, self.name)
        tem_par = any(v is not None for v in par)
        if tem_par and any(v is None for v in par):
            raise ValueError("o par nome/valor exige from, name_key, value_key e name")
        if tem_par == (self.path is not None):
            raise ValueError("a condição usa path ou o par nome/valor (from...), um dos dois")
        declarados = [
            n for n in OPERADORES_EXCLUSAO if ("in_" if n == "in" else n) in self.model_fields_set
        ]
        if len(declarados) > 1:
            raise ValueError(f"um operador por condição, recebidos: {', '.join(declarados)}")
        if not declarados and not tem_par:
            raise ValueError("condição com path exige um operador: exists, equals ou in")
        if "exists" in declarados and self.exists is None:
            raise ValueError("exists deve ser true ou false")
        if "in" in declarados and self.in_ is None:
            raise ValueError("in deve ser uma lista")
        return self


class ExcludeSpec(_SpecModel):
    """Regra de exclusão (D87): itens brutos que casam ``quando`` saem como ``exclude:<motivo>``."""

    motivo: str = Field(min_length=1, pattern=r"^[A-Za-z0-9_]+$")
    quando: CondicaoSpec


class ExtractSpec(_SpecModel):
    """Como extrair os itens brutos de uma página.

    - ``exclude`` (D87): regras avaliadas no item bruto depois do ``require``; o excluído
      conta como ``exclude:<motivo>`` e sai do denominador de ``expect.min_valid_ratio``;
    - ``canonical_key`` (D90): chave do payload com a URL canônica da página servida; sem
      ela, nada é conferido;
    - ``page_index_key`` (D91): chave do payload com o índice da página servida; sem ela,
      nada é conferido;
    - ``expansion_key`` (D121 item 3): chave do payload que marca que a fonte completou a
      página com resultados de fora do pedido (por exemplo, uma região ampliada); presente com
      valor não vazio (nem nulo, falso, texto, lista ou objeto vazio), a página é aproveitada e
      é a última da busca. Sem ela, nada é conferido.
    """

    type: Literal["rsc_json"]
    items_key: str
    require: list[str] = Field(default_factory=list)
    exclude: list[ExcludeSpec] = Field(default_factory=list)
    total_key: str | None = None
    page_size_key: str | None = None
    canonical_key: str | None = None
    page_index_key: str | None = None
    expansion_key: str | None = None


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


#: Conversões nomeadas de um valor de parâmetro para a URL (D78).
#: ``str``: o valor como texto (``true``/``false`` para booleanos);
#: ``cents_to_units_floor``/``cents_to_units_ceil``: inteiro em centésimos dividido por 100,
#: arredondado para baixo/para cima (por exemplo centavos para reais).
Conversao = Literal["str", "cents_to_units_floor", "cents_to_units_ceil"]

#: Marcador ``{parametro}`` num segmento de caminho.
MARCADOR = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)\}")


class QueryParamSpec(_SpecModel):
    """Um parâmetro de consulta da URL: de qual parâmetro de busca vem e como é convertido."""

    param: str
    convert: Conversao = "str"


class SearchSpec(_SpecModel):
    """Bloco ``search`` (D78): como os parâmetros de busca viram URLs.

    - ``base_url``: início da URL (padrão: o ``base_url`` da raiz da spec);
    - ``path``: segmentos de caminho, cada um com texto literal e marcadores ``{parametro}``;
      um segmento em que algum marcador não tem valor (ausente, nulo ou lista vazia) é omitido;
    - ``maps``: por parâmetro, valor -> trecho de caminho (literal, pode ter ``/``); com mapa,
      valor sem entrada é erro de uso; sem mapa, o valor entra como texto escapado;
    - ``expand``: um nome ou uma lista de nomes de parâmetro de lista (D80, D120 item 3); cada
      elemento gera uma busca e, com vários nomes, as buscas são o produto das listas, na ordem
      dada (o primeiro nome varia por último); lista vazia ou ausente não multiplica, e os
      segmentos daquele parâmetro são omitidos;
    - ``expand_paths``: caminho próprio por valor de um parâmetro de ``expand`` (D94), no
      formato ``{parametro_do_expand: {valor: [segmentos]}}``; a busca desse valor usa a lista
      dada no lugar de ``path``, com os mesmos marcadores, ``maps`` e regras; valores não
      listados seguem ``path``. No máximo um dos parâmetros de ``expand`` tem caminho próprio
      (D120 item 3);
    - ``expand_objects``: parâmetros de ``expand`` cujos elementos são objetos (D121 item 2),
      no formato ``{parametro_do_expand: [chaves]}``; cada elemento tem exatamente essas
      chaves, que são somadas aos parâmetros daquela busca (sem produto entre elas). As chaves
      são citadas em ``path`` no lugar do próprio parâmetro, que não vai para o caminho nem
      tem caminho próprio;
    - ``query``: nome na URL -> ``QueryParamSpec``; valor ausente ou nulo não entra.
    """

    base_url: str | None = None
    path: list[str] = Field(default_factory=list)
    maps: dict[str, dict[str, str]] = Field(default_factory=dict)
    expand: str | list[str] | None = None
    expand_paths: dict[str, dict[str, list[str]]] = Field(default_factory=dict)
    expand_objects: dict[str, list[str]] = Field(default_factory=dict)
    query: dict[str, QueryParamSpec] = Field(default_factory=dict)

    def nomes_expand(self) -> list[str]:
        """Os parâmetros de ``expand``, na ordem dada (D120 item 3); vazio sem ``expand``."""
        if self.expand is None:
            return []
        return [self.expand] if isinstance(self.expand, str) else list(self.expand)

    def param_com_caminho(self) -> str | None:
        """O parâmetro de ``expand`` que tem caminho próprio em ``expand_paths`` (D94)."""
        return next((n for n in self.nomes_expand() if n in self.expand_paths), None)

    def caminhos_alternativos(self) -> dict[str, list[str]]:
        """Valor do parâmetro com caminho próprio -> segmentos (D94); vazio se não houver."""
        nome = self.param_com_caminho()
        return self.expand_paths[nome] if nome is not None else {}

    def caminho_para(self, valor: Any) -> list[str]:
        """Segmentos da busca em que o parâmetro com caminho próprio vale ``valor`` (D94)."""
        if isinstance(valor, (str, int)) and not isinstance(valor, bool):
            proprio = self.caminhos_alternativos().get(str(valor))
            if proprio is not None:
                return proprio
        return self.path

    def params_do_caminho(self) -> list[str]:
        """Nomes dos parâmetros citados em ``path`` e em ``expand_paths``, na ordem."""
        segmentos = [*self.path]
        for proprio in self.caminhos_alternativos().values():
            segmentos.extend(proprio)
        return [m for seg in segmentos for m in MARCADOR.findall(seg)]

    def caminhos_literais(self, base_url: str) -> list[str]:
        """Início literal do caminho de cada busca possível, sob ``base_url`` (D96).

        Um por lista de segmentos (``path`` e cada caminho próprio): os primeiros segmentos sem
        marcador, juntos ao caminho da ``base_url``. Se um segmento com marcador interrompe a
        lista, o resultado termina em ``/`` (o caminho continua, e o resto não é conferido);
        lista que começa por marcador não gera entrada.
        """
        raiz = urlsplit(base_url).path.rstrip("/")
        resultado: list[str] = []
        for segmentos in [self.path, *self.caminhos_alternativos().values()]:
            literais: list[str] = []
            interrompido = False
            for seg in segmentos:
                if "{" in seg:
                    interrompido = True
                    break
                limpo = quote(seg, safe="/-_.~").strip("/")
                if limpo:
                    literais.append(limpo)
            if interrompido and not literais:
                continue
            caminho = "/".join([raiz, *literais])
            resultado.append(caminho + "/" if interrompido else caminho)
        return resultado

    def _valida_objetos(self, nomes: list[str], no_path: set[str]) -> None:
        """D121 item 2: ``expand_objects`` só de parâmetros de ``expand``, com chaves citadas
        em ``path``, sem repetir nem colidir com outro parâmetro de ``expand``; o próprio
        parâmetro não vai para o caminho nem tem caminho próprio."""
        fora = sorted(set(self.expand_objects) - set(nomes))
        if fora:
            raise ValueError(
                f"expand_objects de parâmetros que não são de expand: {', '.join(fora)}"
            )
        citados = set(self.params_do_caminho())
        for nome, chaves in self.expand_objects.items():
            if not chaves:
                raise ValueError(f"expand_objects.{nome}: lista de chaves vazia")
            repetidas = sorted({c for c in chaves if chaves.count(c) > 1})
            if repetidas:
                raise ValueError(f"expand_objects.{nome}: chave repetida: {', '.join(repetidas)}")
            colidem = sorted(set(chaves) & set(nomes))
            if colidem:
                raise ValueError(
                    f"expand_objects.{nome}: chave com o nome de um parâmetro de expand: "
                    f"{', '.join(colidem)}"
                )
            faltam = [c for c in chaves if c not in no_path]
            if faltam:
                raise ValueError(
                    f"expand_objects.{nome}: chave que não aparece em path: {', '.join(faltam)}"
                )
            if nome in citados:
                raise ValueError(
                    f"expand_objects.{nome}: o parâmetro é lista de objetos e não vai para o "
                    "caminho; cite as chaves dele"
                )
            if nome in self.expand_paths:
                raise ValueError(
                    f"expand_paths.{nome}: parâmetro de objetos não tem caminho próprio"
                )

    @model_validator(mode="after")
    def _referencias(self) -> SearchSpec:
        no_caminho = set(self.params_do_caminho())
        sem_uso = sorted(set(self.maps) - no_caminho)
        if sem_uso:
            raise ValueError(f"maps de parâmetros fora de path: {', '.join(sem_uso)}")
        nomes = self.nomes_expand()
        if isinstance(self.expand, list) and not nomes:
            raise ValueError("expand com lista vazia: omita expand")
        repetidos = sorted({n for n in nomes if nomes.count(n) > 1})
        if repetidos:
            raise ValueError(f"expand com parâmetro repetido: {', '.join(repetidos)}")
        no_path = {m for seg in self.path for m in MARCADOR.findall(seg)}
        self._valida_objetos(nomes, no_path)
        for nome in nomes:
            if nome not in no_path and nome not in self.expand_objects:
                raise ValueError(f"expand {nome!r} não aparece em path")
        fora = sorted(set(self.expand_paths) - set(nomes))
        if fora:
            raise ValueError(
                f"expand_paths de parâmetros que não são o de expand: {', '.join(fora)}"
            )
        if len(self.expand_paths) > 1:
            raise ValueError(
                "expand_paths: no máximo um dos parâmetros de expand pode ter caminho próprio "
                f"(D120), recebeu {', '.join(sorted(self.expand_paths))}"
            )
        com_caminho = self.param_com_caminho()
        for valor, proprio in self.caminhos_alternativos().items():
            if not proprio:
                raise ValueError(
                    f"expand_paths.{com_caminho}.{valor}: lista de segmentos vazia "
                    "(a busca iria só para a base_url)"
                )
            for seg in proprio:
                for m in MARCADOR.findall(seg):
                    if m == com_caminho and m in self.maps and valor not in self.maps[m]:
                        raise ValueError(
                            f"expand_paths.{m}.{valor}: o caminho cita {{{m}}}, mas "
                            f"{valor!r} não está em maps.{m}"
                        )
        segmentos = [*self.path]
        for proprio in self.caminhos_alternativos().values():
            segmentos.extend(proprio)
        for seg in segmentos:
            resto = MARCADOR.sub("", seg)
            if "{" in resto or "}" in resto:
                raise ValueError(f"segmento de path com marcador malformado: {seg!r}")
        return self


class PaginationSpec(_SpecModel):
    """Bloco ``pagination`` (D81): parâmetro de página, valor da 1ª página e teto de páginas.

    A 1ª página vai sem o parâmetro; a página ``n`` (contando de 1) leva
    ``param = start + n - 1``. ``--max-pages`` no CLI sobrescreve ``max_pages``.
    """

    param: str
    start: int = Field(default=1, ge=0)
    max_pages: int = Field(default=3, ge=1)


class SourceSpec(_SpecModel):
    """Spec completa de uma fonte."""

    source: str
    name: str | None = None
    base_url: str | None = None
    vertical: str
    robots_policy: Literal["strict", "ignore"] = "strict"
    last_verified: date | None = None
    fetch: FetchSpec = Field(default_factory=FetchSpec)
    search: SearchSpec | None = None
    pagination: PaginationSpec | None = None
    #: Campo de ``fields`` que identifica o item na run (D82): repetidos são descartados.
    identity: str | None = None
    extract: ExtractSpec
    expect: ExpectSpec = Field(default_factory=ExpectSpec)
    fields: dict[str, FieldSpec]
    attributes: AttributesSpec | None = None

    @model_validator(mode="after")
    def _coerencia_da_busca(self) -> SourceSpec:
        if self.identity is not None and self.identity not in self.fields:
            raise ValueError(f"identity {self.identity!r} não é um campo de fields")
        if self.search is not None and (self.search.base_url or self.base_url) is None:
            raise ValueError("search sem base_url (nem em search nem na raiz da spec)")
        if self.search is not None and self.fetch.guards.allowed_path_prefixes:
            prefixos = tuple(self.fetch.guards.allowed_path_prefixes)
            base = self.search.base_url or self.base_url or ""
            for caminho in self.search.caminhos_literais(base):
                if not caminho.startswith(prefixos):
                    raise ValueError(
                        f"search monta o caminho {caminho!r}, fora de "
                        f"fetch.guards.allowed_path_prefixes ({', '.join(prefixos)})"
                    )
        if self.pagination is not None and self.search is None:
            raise ValueError("pagination exige o bloco search")
        if (
            self.search is not None
            and self.pagination is not None
            and self.pagination.param in self.search.query
        ):
            raise ValueError(
                f"o parâmetro de página {self.pagination.param!r} também está em search.query"
            )
        return self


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
