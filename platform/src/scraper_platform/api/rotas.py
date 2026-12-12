"""Rotas da API (S8): saúde, verticais, monitoramentos, ofertas, verificações e busca avulsa.

Códigos comuns: 401 sem token (middleware, D112 item 2), 404 recurso inexistente, 422 entrada
inválida (modelo, parâmetros da vertical ou ``CHECK`` do banco, D112 item 8), 503 quando a rota
precisa do agendador e ele não está ligado neste processo (D111 itens 3 e 4).

Toda rota que cria, altera ou apaga monitoramento chama ``Agendador.reconciliar`` logo depois
da escrita quando o agendador está neste processo (D111 item 2).
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.security import HTTPBearer
from scraper_engine import VerticalError, valida_params

from scraper_platform.agendador import (
    Agendador,
    MonitoramentoArquivadoError,
    MonitoramentoEmExecucaoError,
)
from scraper_platform.api.modelos import (
    BuscaEntrada,
    BuscaFonte,
    BuscaSaida,
    EventosVistos,
    ExecucaoAceita,
    MonitoramentoAlteracao,
    MonitoramentoEntrada,
    MonitoramentoSaida,
    OfertaSaida,
    OpcoesSaida,
    Saude,
    VerificacaoSaida,
    VerticalSaida,
)
from scraper_platform.api.recursos import Recursos, recursos
from scraper_platform.executor import CatalogoDesatualizadoError, SemFonteAtivaError
from scraper_platform.store import (
    Monitoramento,
    NovoMonitoramento,
    OpcoesMonitoramento,
    atualizar_monitoramento,
    criar_monitoramento,
    definir_fontes,
    excluir_monitoramento,
    fontes_do_monitoramento,
    fontes_escolhidas,
    listar_monitoramentos,
    listar_presencas,
    listar_verificacoes,
    listar_verticais,
    marcar_eventos_vistos,
    obter_monitoramento,
)

#: Teto de ``limite`` nas listas (D112 item 6).
LIMITE_MAXIMO = 200
#: ``limite`` quando a pessoa não diz (os docs não fixam; ver as pendências da S8).
LIMITE_PADRAO = 50

Rec = Annotated[Recursos, Depends(recursos)]
Limite = Annotated[int, Query(ge=1, le=LIMITE_MAXIMO)]
Deslocamento = Annotated[int, Query(ge=0)]

# Só documenta o esquema no OpenAPI: quem confere o token é o middleware ``ExigeToken``.
_bearer = [Depends(HTTPBearer(auto_error=False))]

aberto = APIRouter(tags=["saúde"])
verticais = APIRouter(prefix="/verticais", tags=["verticais"], dependencies=_bearer)
monitoramentos = APIRouter(prefix="/monitoramentos", tags=["monitoramentos"], dependencies=_bearer)
busca = APIRouter(prefix="/busca", tags=["busca"], dependencies=_bearer)


# ---------------------------------------------------------------- saúde


@aberto.get("/health")
async def saude(request: Request) -> Saude:
    """Aberto, sem token (D112 item 3): ``ok`` e se o agendador roda neste processo."""
    r: Recursos | None = getattr(request.app.state, "recursos", None)
    return Saude(agendador=r is not None and r.agendador is not None)


# ---------------------------------------------------------------- verticais


@verticais.get("")
async def listar(rec: Rec) -> list[VerticalSaida]:
    """Verticais do catálogo, com as fontes e se estão ativas (D112 item 5)."""
    return [VerticalSaida.model_validate(v) for v in listar_verticais(rec.conn)]


@verticais.get("/{slug}/schema")
async def schema(slug: str, rec: Rec) -> dict[str, Any]:
    """``model_json_schema()`` do modelo de parâmetros da vertical; 404 sem modelo (item 5)."""
    try:
        registro = rec.resolver_vertical(slug)
    except VerticalError as exc:
        raise HTTPException(404, str(exc)) from exc
    if registro.modelo_params is None:
        raise HTTPException(404, f"a vertical {slug!r} não tem modelo de parâmetros")
    return registro.modelo_params.model_json_schema()


# ---------------------------------------------------------------- monitoramentos


def _saida(rec: Recursos, mon: Monitoramento) -> MonitoramentoSaida:
    return MonitoramentoSaida(
        id=mon.id,
        vertical=mon.vertical_slug,
        titulo=mon.titulo,
        estado=mon.estado,  # type: ignore[arg-type]  # o CHECK do banco garante o valor
        frequencia_min=mon.frequencia_min,
        hora_diario_min=mon.hora_diario_min,
        notificar=mon.notificar,
        parametros=mon.parametros,
        parametros_versao=mon.parametros_versao,
        opcoes=OpcoesSaida(
            queda_min_cent=mon.opcoes.queda_min_cent, sumico_apos=mon.opcoes.sumico_apos
        ),
        fontes=fontes_escolhidas(rec.conn, mon.id),
        referencia_cidade=mon.referencia_cidade,
        referencia_uf=mon.referencia_uf,
        ultima_execucao_em=mon.ultima_execucao_em,
        ultima_falha_em=mon.ultima_falha_em,
        ultima_falha_msg=mon.ultima_falha_msg,
        criado_em=mon.criado_em,
        atualizado_em=mon.atualizado_em,
    )


def _obter(rec: Recursos, monitoramento_id: int) -> Monitoramento:
    mon = obter_monitoramento(rec.conn, monitoramento_id)
    if mon is None:
        raise HTTPException(404, f"monitoramento {monitoramento_id} não existe")
    return mon


def _valida_parametros(rec: Recursos, vertical: str, parametros: dict[str, Any]) -> dict[str, Any]:
    """Validação da vertical (D77, D112 item 8); ``ParamsError`` vira 422 no ``app``."""
    try:
        registro = rec.resolver_vertical(vertical)
    except VerticalError as exc:
        raise HTTPException(422, str(exc)) from exc
    if registro.modelo_params is None:
        return dict(parametros)
    return valida_params(registro.modelo_params, parametros)


def _opcoes(atual: OpcoesMonitoramento, novas: dict[str, Any] | None) -> OpcoesMonitoramento:
    mudancas = {k: v for k, v in (novas or {}).items() if v is not None}
    try:
        return OpcoesMonitoramento(
            queda_min_cent=mudancas.get("queda_min_cent", atual.queda_min_cent),
            sumico_apos=mudancas.get("sumico_apos", atual.sumico_apos),
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


def _reconcilia(rec: Recursos) -> None:
    """D111 item 2: com o agendador neste processo, os jobs mudam logo após a escrita."""
    if rec.agendador is not None:
        rec.agendador.reconciliar()


@monitoramentos.get("")
async def listar_monitoramentos_(
    rec: Rec,
    limite: Limite = LIMITE_PADRAO,
    deslocamento: Deslocamento = 0,
) -> list[MonitoramentoSaida]:
    """Monitoramentos em ordem de ``id``."""
    lista = listar_monitoramentos(rec.conn, limite=limite, deslocamento=deslocamento)
    return [_saida(rec, m) for m in lista]


@monitoramentos.post("", status_code=201)
async def criar(entrada: MonitoramentoEntrada, rec: Rec) -> MonitoramentoSaida:
    parametros = _valida_parametros(rec, entrada.vertical, entrada.parametros)
    novo = NovoMonitoramento(
        vertical_slug=entrada.vertical,
        titulo=entrada.titulo,
        frequencia_min=entrada.frequencia_min,
        hora_diario_min=entrada.hora_diario_min,
        notificar=entrada.notificar,
        parametros=parametros,
        opcoes=_opcoes(
            OpcoesMonitoramento(), entrada.opcoes.model_dump() if entrada.opcoes else None
        ),
        fontes=entrada.fontes,
        referencia_cidade=entrada.referencia_cidade,
        referencia_uf=entrada.referencia_uf,
    )
    try:
        mon_id = criar_monitoramento(rec.conn, novo, agora=rec.agora())
    except LookupError as exc:  # vertical ou fonte fora do catálogo
        raise HTTPException(422, str(exc)) from exc
    _reconcilia(rec)
    return _saida(rec, _obter(rec, mon_id))


@monitoramentos.get("/{monitoramento_id}")
async def obter(monitoramento_id: int, rec: Rec) -> MonitoramentoSaida:
    return _saida(rec, _obter(rec, monitoramento_id))


@monitoramentos.patch("/{monitoramento_id}")
async def alterar(
    monitoramento_id: int, entrada: MonitoramentoAlteracao, rec: Rec
) -> MonitoramentoSaida:
    """Altera só os campos enviados; arquivar é ``estado: arquivado`` (D112 item 9)."""
    mon = _obter(rec, monitoramento_id)
    enviados = entrada.model_dump(exclude_unset=True)
    for nome in ("parametros", "opcoes", "fontes", "estado"):
        if nome in enviados and enviados[nome] is None:
            raise HTTPException(422, f"{nome} não pode ser nulo")
    campos: dict[str, Any] = {
        nome: enviados[nome]
        for nome in ("titulo", "estado", "frequencia_min", "hora_diario_min", "notificar")
        if nome in enviados
    }
    if "parametros" in enviados:
        campos["parametros"] = _valida_parametros(rec, mon.vertical_slug, enviados["parametros"])
    if "opcoes" in enviados:
        campos["opcoes"] = _opcoes(mon.opcoes, enviados["opcoes"])
    agora = rec.agora()
    try:
        if "fontes" in enviados:
            definir_fontes(rec.conn, monitoramento_id, enviados["fontes"], agora=agora)
        atualizar_monitoramento(rec.conn, monitoramento_id, agora=agora, **campos)
    except LookupError as exc:  # fonte fora do catálogo
        raise HTTPException(422, str(exc)) from exc
    finally:
        _reconcilia(rec)
    return _saida(rec, _obter(rec, monitoramento_id))


@monitoramentos.delete("/{monitoramento_id}", status_code=204)
async def apagar(monitoramento_id: int, rec: Rec) -> Response:
    """Apaga o monitoramento e o que é dele (D112 item 9)."""
    if not excluir_monitoramento(rec.conn, monitoramento_id):
        raise HTTPException(404, f"monitoramento {monitoramento_id} não existe")
    _reconcilia(rec)
    return Response(status_code=204)


def _agendador(rec: Recursos, para: str) -> Agendador:
    if rec.agendador is None:
        raise HTTPException(503, f"{para} precisa do agendador, que não roda neste processo")
    return rec.agendador


def _tem_fonte_ativa(rec: Recursos, monitoramento_id: int) -> bool:
    slugs = fontes_do_monitoramento(rec.conn, monitoramento_id)
    if not slugs:
        return False
    marcas = ",".join("?" * len(slugs))
    linha = rec.conn.execute(
        f"SELECT 1 FROM fonte WHERE ativa = 1 AND slug IN ({marcas})",  # noqa: S608
        slugs,
    ).fetchone()
    return linha is not None


@monitoramentos.post("/{monitoramento_id}/executar", status_code=202)
async def executar(monitoramento_id: int, rec: Rec) -> ExecucaoAceita:
    """Execução manual em segundo plano (D111 item 3); o front acompanha pelas verificações.

    409 se já está rodando, se está arquivado (D107 item 3, D110 item 4) ou se não tem fonte
    ativa (nada seria gravado, D105 item 5); 503 sem agendador neste processo.
    """
    agendador = _agendador(rec, "a execução manual")
    _obter(rec, monitoramento_id)
    if not _tem_fonte_ativa(rec, monitoramento_id):
        raise HTTPException(409, f"monitoramento {monitoramento_id} sem fonte ativa")
    try:
        agendador.iniciar_manual(monitoramento_id)
    except (MonitoramentoArquivadoError, MonitoramentoEmExecucaoError) as exc:
        raise HTTPException(409, str(exc)) from exc
    return ExecucaoAceita(monitoramento_id=monitoramento_id)


@monitoramentos.get("/{monitoramento_id}/ofertas")
async def ofertas(
    monitoramento_id: int,
    rec: Rec,
    limite: Limite = LIMITE_PADRAO,
    deslocamento: Deslocamento = 0,
    incluir_excluidos: bool = False,
) -> list[OfertaSaida]:
    """Lista do monitoramento em ordem de ``ultima_vez`` decrescente (D112 item 6)."""
    _obter(rec, monitoramento_id)
    linhas = listar_presencas(
        rec.conn,
        monitoramento_id,
        incluir_excluidos=incluir_excluidos,
        limite=limite,
        deslocamento=deslocamento,
    )
    return [OfertaSaida.model_validate(r) for r in linhas]


@monitoramentos.get("/{monitoramento_id}/verificacoes")
async def verificacoes(
    monitoramento_id: int,
    rec: Rec,
    limite: Limite = LIMITE_PADRAO,
    deslocamento: Deslocamento = 0,
) -> list[VerificacaoSaida]:
    """Verificações da mais recente para a mais antiga (D112 item 7)."""
    _obter(rec, monitoramento_id)
    linhas = listar_verificacoes(
        rec.conn, monitoramento_id, limite=limite, deslocamento=deslocamento
    )
    return [VerificacaoSaida.model_validate(v) for v in linhas]


@monitoramentos.post("/{monitoramento_id}/eventos/vistos")
async def eventos_vistos(monitoramento_id: int, rec: Rec) -> EventosVistos:
    """Marca todos os eventos do monitoramento como vistos (D112 item 10)."""
    _obter(rec, monitoramento_id)
    marcados = marcar_eventos_vistos(rec.conn, monitoramento_id, agora=rec.agora())
    return EventosVistos(marcados=marcados)


# ---------------------------------------------------------------- busca avulsa


@busca.post("")
async def buscar(entrada: BuscaEntrada, rec: Rec) -> BuscaSaida:
    """Busca síncrona; não grava ofertas nem verificação (D111 item 4).

    422 para parâmetros inválidos, vertical fora do catálogo ou fonte de outra vertical; 409
    sem fonte ativa ou com o catálogo desatualizado; 503 sem agendador neste processo.
    """
    agendador = _agendador(rec, "a busca avulsa")
    try:
        resultados = await agendador.busca_avulsa(
            entrada.vertical, entrada.parametros, entrada.fontes
        )
    except VerticalError as exc:
        raise HTTPException(422, str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(422, str(exc)) from exc
    except (SemFonteAtivaError, CatalogoDesatualizadoError) as exc:
        raise HTTPException(409, str(exc)) from exc
    return BuscaSaida(
        vertical=entrada.vertical,
        fontes=[
            BuscaFonte(
                fonte=r.fonte_slug,
                outcome=r.outcome,
                stop_reason=r.stop_reason,
                itens=len(r.itens),
            )
            for r in resultados
        ],
        itens=[dict(i) for r in resultados for i in r.itens],
    )
