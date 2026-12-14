"""Modelos Pydantic de entrada e saída da API (D112 item 1).

Os limites numéricos e de texto que o banco já confere (``CHECK`` da migração) não são
repetidos aqui: a violação vira 422 (D112 item 8). Os parâmetros de busca são um objeto
validado pelo modelo da vertical (D77), não por estes modelos.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from scraper_platform.config import Autenticacao

EstadoMonitoramento = Literal["ativo", "pausado", "arquivado"]


class _Fechado(BaseModel):
    """Entrada com chave desconhecida recusada (422)."""

    model_config = ConfigDict(extra="forbid")


# ---------------------------------------------------------------- saúde e verticais


class Saude(BaseModel):
    status: Literal["ok"] = "ok"
    #: O agendador roda neste processo (D111 item 1, D112 item 3).
    agendador: bool
    #: Modo da API (D122 item 4): com ``desligada``, o front não pede token.
    autenticacao: Autenticacao


class FonteSaida(BaseModel):
    slug: str
    nome: str
    ativa: bool


class VerticalSaida(BaseModel):
    slug: str
    nome: str
    fontes: list[FonteSaida]


# ---------------------------------------------------------------- monitoramentos


class Opcoes(_Fechado):
    """``opcoes_json`` (D103 item 2); a validação fina é a de ``OpcoesMonitoramento``."""

    queda_min_cent: int | None = None
    sumico_apos: int | None = None


class OpcoesSaida(BaseModel):
    queda_min_cent: int
    sumico_apos: int


class MonitoramentoEntrada(_Fechado):
    vertical: str
    titulo: str
    frequencia_min: int
    hora_diario_min: int | None = None
    notificar: bool = True
    parametros: dict[str, Any]
    opcoes: Opcoes | None = None
    #: Slugs das fontes; vazio = todas as fontes da vertical (I10).
    fontes: list[str] = Field(default_factory=list)


class MonitoramentoAlteracao(_Fechado):
    """Só os campos enviados mudam; ``hora_diario_min: null`` limpa o valor."""

    titulo: str | None = None
    estado: EstadoMonitoramento | None = None
    frequencia_min: int | None = None
    hora_diario_min: int | None = None
    notificar: bool | None = None
    parametros: dict[str, Any] | None = None
    opcoes: Opcoes | None = None
    fontes: list[str] | None = None


class MonitoramentoSaida(BaseModel):
    id: int
    vertical: str
    titulo: str
    estado: EstadoMonitoramento
    frequencia_min: int
    hora_diario_min: int | None
    notificar: bool
    parametros: dict[str, Any]
    parametros_versao: int
    opcoes: OpcoesSaida
    #: Fontes escolhidas; vazio = todas as fontes da vertical (I10).
    fontes: list[str]
    ultima_execucao_em: str | None
    ultima_falha_em: str | None
    ultima_falha_msg: str | None
    criado_em: str
    atualizado_em: str


class ExecucaoAceita(BaseModel):
    monitoramento_id: int
    status: Literal["aceita"] = "aceita"


class EventosVistos(BaseModel):
    marcados: int


# ---------------------------------------------------------------- ofertas e verificações


class OfertaSaida(BaseModel):
    """Uma linha da lista do monitoramento (``listar_presencas``).

    Nomes das colunas da ``oferta`` (D52); ``tipo_imovel`` é o slug. Sem coordenadas nem
    distância (D119 item 1).
    """

    anuncio_id: int
    fonte_slug: str
    codigo_na_fonte: str
    link: str
    titulo: str
    finalidade: str | None
    preco_venda_cent: int | None
    preco_aluguel_cent: int | None
    condominio_cent: int | None
    iptu_cent: int | None
    total_mensal_cent: int | None
    total_completo: bool | None
    uf: str | None
    cidade: str | None
    bairro: str | None
    tipo_imovel: str | None
    area_m2: float | None
    quartos: int | None
    banheiros: int | None
    vagas: int | None
    primeira_vez: str
    ultima_vez: str
    favorito: bool
    excluido: bool
    motivo_exclusao: str | None


class VerificacaoSaida(BaseModel):
    id: int
    monitoramento_id: int
    origem: str
    status: str
    baseline: bool
    iniciada_em: str
    finalizada_em: str | None
    paginas: int
    itens_brutos: int
    itens_validos: int
    itens_filtrados: int
    novos: int
    quedas: int
    reaparecidos: int
    estatisticas: dict[str, Any] | None
    erro: str | None


class FavoritoEntrada(_Fechado):
    """Favorito da oferta neste monitoramento (I9; dicionário 4.7)."""

    favorito: bool


class ExclusaoEntrada(_Fechado):
    """Exclusão da oferta neste monitoramento (I9; dicionário 4.7, C5).

    ``motivo`` é obrigatório ao excluir e ignorado ao desfazer (``marcar_exclusao``).
    """

    excluido: bool
    motivo: Literal["encerrado", "descartado"] | None = None


class SumidoSaida(BaseModel):
    """Um anúncio sumido (D98): ausente em ``ausencias`` verificações completas."""

    anuncio_id: int
    fonte_slug: str
    codigo_na_fonte: str
    titulo: str
    link: str
    ultima_vez: str
    ausencias: int


class EventoSaida(BaseModel):
    """Um evento do monitoramento (dicionário 4.8); ``dados`` é o ``dados_json`` já lido."""

    id: int
    tipo: Literal["novo", "queda_preco", "reaparecido"]
    dados: dict[str, Any] | None
    criado_em: str
    vista_em: str | None
    notificado_em: str | None
    verificacao_id: int
    anuncio_id: int
    codigo_na_fonte: str
    titulo: str


class HistoricoSaida(BaseModel):
    """Um estado da oferta (``historico_ofertas``) e o que mudou em relação ao anterior."""

    id: int
    vigente_desde: str
    visto_ate: str
    substituida_em: str | None
    preco_venda_cent: int | None
    preco_aluguel_cent: int | None
    condominio_cent: int | None
    iptu_cent: int | None
    total_mensal_cent: int | None
    preco_anterior_fonte_cent: int | None
    mudanca: Literal["inicial", "preco", "custos", "outro"]


# ---------------------------------------------------------------- busca avulsa


class BuscaEntrada(_Fechado):
    vertical: str
    parametros: dict[str, Any]
    #: Slugs das fontes; vazio = todas as fontes ativas da vertical.
    fontes: list[str] = Field(default_factory=list)


class BuscaFonte(BaseModel):
    fonte: str
    outcome: str
    stop_reason: str
    itens: int


class BuscaSaida(BaseModel):
    vertical: str
    fontes: list[BuscaFonte]
    #: Itens da vertical (D51, D52), na ordem das fontes.
    itens: list[dict[str, Any]]


# ---------------------------------------------------------------- push (D124)


class ChavePush(BaseModel):
    #: Chave VAPID pública, base64url (``applicationServerKey`` do navegador).
    chave_publica: str


class ChavesInscricao(BaseModel):
    p256dh: str = Field(min_length=1)
    auth: str = Field(min_length=1)


class InscricaoEntrada(BaseModel):
    """``PushSubscription.toJSON()`` mais o ``user_agent`` (contrato da D124). Chaves a mais
    (como o ``expirationTime`` do navegador) são ignoradas."""

    endpoint: str = Field(min_length=1, pattern=r"^https://")
    keys: ChavesInscricao
    user_agent: str | None = None


class DesinscricaoEntrada(BaseModel):
    endpoint: str = Field(min_length=1)


class TestePush(BaseModel):
    enviadas: int
    falhas: int
