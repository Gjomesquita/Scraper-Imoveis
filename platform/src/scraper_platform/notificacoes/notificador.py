"""O que notifica e quando (D124).

- **Depois de cada execução** de um monitoramento (agendada ou manual; a busca avulsa não
  notifica), ``apos_execucao`` junta numa notificação só as novidades (``novo``) e as quedas de
  preço (``queda_preco``) pendentes do monitoramento (itens 2 e 3). A fila é a de
  ``listar_eventos_para_notificar``: só monitoramentos com ``notificar`` ligado e sem o ``novo``
  renovado (D98 item 4). ``reaparecido`` não entra no texto (item 3). Todos os eventos da fila do
  monitoramento são marcados com ``notificado_em`` **antes** do envio, mesmo sem inscrição
  ativa ou sem chave VAPID: nada é reenviado depois (item 5). ``tag`` = ``mon-{id}``; o clique
  abre ``/?monitoramento={id}``.
- **Fonte bloqueada**: ``fonte_bloqueada`` é o ``ao_abrir_disjuntor`` do ``SqliteHealthStore``;
  agenda no laço uma notificação na hora, fora da fila de eventos (item 4). ``tag`` =
  ``fonte-{slug}``; texto da plataforma.
- **Teste**: ``enviar_teste`` manda uma notificação a todas as inscrições ativas (rota
  ``POST /push/teste``).

O envio a cada inscrição roda numa thread (``asyncio.to_thread``), fora do laço de eventos; o
banco só é lido e escrito no laço (D107 item 1). Desfecho de cada envio (item 8): 404 ou 410
desativa a inscrição, outra falha soma ``falhas_consecutivas``, sucesso zera e grava
``ultimo_envio_ok_em``. Nenhum erro daqui chega à execução do monitoramento: fica no log.
"""

from __future__ import annotations

import asyncio
import json
import logging
import sqlite3
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from functools import cache
from typing import Any

from scraper_engine import VerticalError, descobrir_vertical

from scraper_platform.config import Config
from scraper_platform.notificacoes.canal import (
    Inscricao,
    Notificacao,
    NotificationChannel,
    ResultadoEnvio,
)
from scraper_platform.notificacoes.textos import (
    TEXTOS_PADRAO,
    EventoTexto,
    TextosError,
    TextosNotificacao,
    caminho_textos,
    carregar_textos,
    corpo_novidades,
    titulo_novidades,
)
from scraper_platform.notificacoes.vapid import confere_vapid
from scraper_platform.notificacoes.webpush import WebPushChannel
from scraper_platform.store import (
    AssinaturaPush,
    listar_assinaturas,
    listar_eventos_para_notificar,
    marcar_notificados,
    obter_monitoramento,
    registrar_envio,
)
from scraper_platform.tempo import agora_utc

log = logging.getLogger("scraper_platform.notificacoes")

#: Tipos de evento que entram no texto das novidades (D124 itens 2 e 3).
TIPOS_NOTIFICADOS = frozenset({"novo", "queda_preco"})

#: Textos da plataforma (D124 item 6).
TITULO_FONTE_BLOQUEADA = "Fonte bloqueada: {fonte}"
CORPO_FONTE_BLOQUEADA = (
    "A fonte bloqueou as buscas e elas foram pausadas; o app tenta de novo sozinho mais tarde."
)
TITULO_TESTE = "Notificação de teste"
CORPO_TESTE = "As notificações deste dispositivo estão funcionando."
TAG_TESTE = "teste"

TextosPorVertical = Callable[[str], TextosNotificacao]


@dataclass(frozen=True)
class ResultadoEnvios:
    enviadas: int = 0
    falhas: int = 0


def textos_da_vertical(slug: str) -> TextosNotificacao:
    """Textos da vertical instalada (entry point, D55): o ``notificacao.yaml`` ao lado do
    ``vertical.yaml``. Sem o arquivo, com a vertical fora do ar ou com o arquivo malformado,
    os textos padrão da plataforma (com aviso no log): a notificação sai assim mesmo."""
    try:
        caminho = caminho_textos(descobrir_vertical(slug).vertical_yaml)
    except VerticalError:
        log.warning("vertical %s não instalada: textos padrão nas notificações", slug)
        return TEXTOS_PADRAO
    if not caminho.is_file():
        log.warning("%s não existe: textos padrão nas notificações", caminho)
        return TEXTOS_PADRAO
    try:
        return carregar_textos(caminho)
    except TextosError:
        log.exception("textos de notificação inválidos: usando os padrão")
        return TEXTOS_PADRAO


class Notificador:
    """Monta e envia as notificações. ``canal`` ``None`` = push desligado (sem chave VAPID):
    os eventos são marcados do mesmo jeito e nada é enviado.

    ``textos`` dá os textos de uma vertical pelo slug (padrão: ``textos_da_vertical``, lido uma
    vez por vertical); ``agora`` é o relógio do ``notificado_em`` e do ``ultimo_envio_ok_em``.
    """

    def __init__(
        self,
        conn: sqlite3.Connection,
        canal: NotificationChannel | None,
        *,
        chave_publica: str | None = None,
        textos: TextosPorVertical | None = None,
        agora: Callable[[], datetime] = agora_utc,
    ) -> None:
        self.conn = conn
        self.canal = canal
        self.chave_publica = chave_publica if canal is not None else None
        self._textos = textos if textos is not None else cache(textos_da_vertical)
        self.agora = agora
        #: Avisos de fonte bloqueada em andamento (referência para o laço não os coletar).
        self._tarefas: set[asyncio.Task[ResultadoEnvios]] = set()

    @classmethod
    def da_config(cls, conn: sqlite3.Connection, config: Config) -> Notificador:
        """Com ``IMOVEIS_VAPID_PRIVATE_KEY``, o Web Push; sem ela, push desligado (aviso no
        log). Configuração inválida levanta ``ConfigError`` (``confere_vapid``)."""
        publica = confere_vapid(config)
        if publica is None:
            log.warning("IMOVEIS_VAPID_PRIVATE_KEY vazia: notificações push desligadas")
            return cls(conn, None)
        canal = WebPushChannel(config.vapid_private_key, config.vapid_subject)
        return cls(conn, canal, chave_publica=publica)

    @property
    def ligado(self) -> bool:
        return self.canal is not None

    # ------------------------------------------------------------ novidades

    async def apos_execucao(self, monitoramento_id: int) -> ResultadoEnvios | None:
        """Notificação de novidades do monitoramento (ver o docstring do módulo).

        Devolve o resultado dos envios, ou ``None`` se nada foi enviado (fila vazia, só
        eventos que não avisam, push desligado). Não levanta: erro fica no log.
        """
        try:
            return await self._apos_execucao(monitoramento_id)
        except Exception:
            log.exception("notificação do monitoramento %d falhou", monitoramento_id)
            return None

    async def _apos_execucao(self, monitoramento_id: int) -> ResultadoEnvios | None:
        fila = listar_eventos_para_notificar(self.conn, monitoramento_id)
        if not fila:
            return None
        marcar_notificados(self.conn, [int(e["id"]) for e in fila], agora=self.agora())
        avisam = [e for e in fila if e["tipo"] in TIPOS_NOTIFICADOS]
        if not avisam or self.canal is None:
            return None
        mon = obter_monitoramento(self.conn, monitoramento_id)
        if mon is None:
            return None
        textos = self._textos(mon.vertical_slug)
        eventos = [self._evento_texto(e, textos) for e in avisam]
        notificacao = Notificacao(
            titulo=titulo_novidades(textos, mon.titulo, len(eventos)),
            corpo=corpo_novidades(textos, mon.titulo, eventos),
            tag=f"mon-{monitoramento_id}",
            url=f"/?monitoramento={monitoramento_id}",
            tipo="novidades",
        )
        return await self.enviar_a_todas(notificacao)

    def _evento_texto(self, evento: dict[str, Any], textos: TextosNotificacao) -> EventoTexto:
        anuncio_id = int(evento["anuncio_id"])
        linha = self.conn.execute("SELECT titulo FROM anuncio WHERE id = ?", (anuncio_id,))
        titulo = linha.fetchone()
        dados: Any = None
        if evento["dados_json"]:
            try:
                dados = json.loads(evento["dados_json"])
            except ValueError:
                dados = None
        preco: int | None = None
        if evento["tipo"] == "novo" and textos.campos_preco:
            preco = self._preco_atual(anuncio_id, textos.campos_preco)
        return EventoTexto(
            tipo=str(evento["tipo"]),
            anuncio=str(titulo[0]) if titulo is not None else "",
            preco_cent=preco,
            dados=dados if isinstance(dados, dict) else None,
        )

    def _preco_atual(self, anuncio_id: int, campos: Sequence[str]) -> int | None:
        """A primeira coluna de ``campos`` não nula no estado atual da oferta (D99)."""
        linha = self.conn.execute(
            "SELECT * FROM oferta WHERE anuncio_id = ? AND substituida_em IS NULL",
            (anuncio_id,),
        ).fetchone()
        if linha is None:
            return None
        colunas = set(linha.keys())
        for campo in campos:
            valor = linha[campo] if campo in colunas else None
            if isinstance(valor, int):
                return valor
        return None

    # ------------------------------------------------------------ fonte bloqueada

    def fonte_bloqueada(self, fonte_slug: str) -> None:
        """``ao_abrir_disjuntor`` do ``SqliteHealthStore``: agenda o aviso no laço em execução
        (D124 item 4). Sem laço em execução, só registra no log."""
        if self.canal is None:
            log.info("disjuntor da fonte %s abriu (push desligado)", fonte_slug)
            return
        try:
            laco = asyncio.get_running_loop()
        except RuntimeError:
            log.warning("disjuntor da fonte %s abriu fora de um laço: sem aviso", fonte_slug)
            return
        tarefa = laco.create_task(self.enviar_fonte_bloqueada(fonte_slug))
        self._tarefas.add(tarefa)
        tarefa.add_done_callback(self._tarefas.discard)

    async def enviar_fonte_bloqueada(self, fonte_slug: str) -> ResultadoEnvios:
        try:
            linha = self.conn.execute(
                "SELECT nome FROM fonte WHERE slug = ?", (fonte_slug,)
            ).fetchone()
            nome = str(linha[0]) if linha is not None else fonte_slug
            notificacao = Notificacao(
                titulo=TITULO_FONTE_BLOQUEADA.format(fonte=nome),
                corpo=CORPO_FONTE_BLOQUEADA,
                tag=f"fonte-{fonte_slug}",
                url="/",
                tipo="fonte_bloqueada",
            )
            return await self.enviar_a_todas(notificacao)
        except Exception:
            log.exception("aviso de fonte bloqueada (%s) falhou", fonte_slug)
            return ResultadoEnvios()

    async def aguardar(self) -> None:
        """Espera os avisos de fonte bloqueada em andamento (testes e encerramento)."""
        await asyncio.gather(*list(self._tarefas), return_exceptions=True)

    # ------------------------------------------------------------ teste e envio

    async def enviar_teste(self) -> ResultadoEnvios:
        """Notificação de teste a todas as inscrições ativas (``POST /push/teste``)."""
        return await self.enviar_a_todas(
            Notificacao(
                titulo=TITULO_TESTE, corpo=CORPO_TESTE, tag=TAG_TESTE, url="/", tipo="teste"
            )
        )

    async def enviar_a_todas(self, notificacao: Notificacao) -> ResultadoEnvios:
        """Envia a todas as inscrições ativas, numa thread, e grava o desfecho de cada uma."""
        canal = self.canal
        if canal is None:
            return ResultadoEnvios()
        assinaturas = listar_assinaturas(self.conn)
        if not assinaturas:
            return ResultadoEnvios()
        resultados = await asyncio.to_thread(_envia_todas, canal, assinaturas, notificacao)
        agora = self.agora()
        enviadas = falhas = 0
        for assinatura, r in zip(assinaturas, resultados, strict=True):
            registrar_envio(
                self.conn,
                assinatura.id,
                ok=r.ok,
                inscricao_morta=r.inscricao_morta,
                agora=agora,
            )
            if r.ok:
                enviadas += 1
            else:
                falhas += 1
                log.warning(
                    "push para a inscrição %d falhou (status %s): %s%s",
                    assinatura.id,
                    r.status_http,
                    r.erro,
                    "; inscrição desativada" if r.inscricao_morta else "",
                )
        return ResultadoEnvios(enviadas=enviadas, falhas=falhas)


def _envia_todas(
    canal: NotificationChannel, assinaturas: Sequence[AssinaturaPush], notificacao: Notificacao
) -> list[ResultadoEnvio]:
    """Roda na thread: um envio por inscrição, em sequência; erro do canal vira falha."""
    resultados: list[ResultadoEnvio] = []
    for a in assinaturas:
        inscricao = Inscricao(a.endpoint, a.chave_p256dh, a.chave_auth)
        try:
            resultados.append(canal.enviar(inscricao, notificacao))
        except Exception as exc:
            resultados.append(ResultadoEnvio(ok=False, erro=f"{type(exc).__name__}: {exc}"))
    return resultados
