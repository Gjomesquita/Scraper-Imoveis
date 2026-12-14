"""Executa um monitoramento de ponta a ponta: motor -> ``ResultadoFonte`` -> banco (S6).

Fluxo de ``executar_monitoramento``:

1. resolve as fontes: as de ``monitoramento_fonte`` ou, se vazio, todas as da vertical (I10),
   sempre só as ativas (D101 item 4); sem nenhuma ativa, levanta ``SemFonteAtivaError`` **sem
   gravar verificação** (D105 item 5);
2. ``iniciar_verificacao`` (a linha nasce com ``finalizada_em`` nulo, D103 item 3);
3. valida de novo os ``parametros_json`` com o modelo da vertical (``valida_params``, D77) e
   confere os hashes da spec e do ``vertical.yaml`` contra o catálogo (D105 item 3);
4. roda ``executar_fonte`` do motor em cada fonte, uma depois da outra (D107 item 5), com o
   ``HealthStore`` da plataforma (D106): o espaçamento e o disjuntor vêm do banco e cada
   requisição vai para ``requisicao_log`` na hora (D109). Disjuntor aberto não é exceção: o motor
   devolve ``skipped_breaker`` e a verificação é gravada ``pulada`` (D108 item 4);
5. converte cada ``RunResult`` em ``ResultadoFonte`` e chama ``registrar_verificacao``.

Erro inesperado em qualquer passo depois do 2 (parâmetro inválido, spec ou catálogo
desatualizado, bug numa fonte, D105 item 4): a verificação é fechada como ``falha``
(``falhar_verificacao``) e a exceção é **relançada**; quem chama (o agendador, a API) decide o
que fazer com ela. Falha de rede/bloqueio de uma fonte não é
exceção: o motor devolve ``outcome`` ``failed`` e o store grava a verificação ``falha``/``parcial``.

A função é assíncrona (o motor é) e há um invólucro síncrono, ``executar_monitoramento``, que usa
``asyncio.run``: chame-o de código síncrono ou de uma thread (``asyncio.to_thread``, D103 item 5),
nunca de dentro de um laço de eventos em execução; ali use ``executar_monitoramento_async``.
A conexão SQLite deve ser a da thread que roda a função.
"""

from __future__ import annotations

import asyncio
import sqlite3
from collections.abc import Callable, Mapping, Sequence
from datetime import datetime
from random import Random
from typing import Any

from scraper_engine import (
    Fetcher,
    HealthStore,
    ParamsError,
    Relogio,
    RunResult,
    VerticalRegistrada,
    descobrir_vertical,
    executar_fonte,
    load_spec,
    load_vertical,
    prepara_buscas,
    requisicoes_previstas,
    valida_params,
)

from scraper_platform.catalogo_motor import hash_arquivo, pasta_de_specs
from scraper_platform.store import (
    ResultadoFonte,
    ResumoVerificacao,
    encerrar_verificacoes_orfas,
    falhar_verificacao,
    fontes_do_monitoramento,
    iniciar_verificacao,
    obter_monitoramento,
    registrar_verificacao,
)
from scraper_platform.store.saude import SqliteHealthStore
from scraper_platform.tempo import agora_utc

__all__ = [
    "CatalogoDesatualizadoError",
    "ExecucaoError",
    "FonteForaDaVerticalError",
    "SemFonteAtivaError",
    "VerticalForaDoCatalogoError",
    "confere_orcamento",
    "encerrar_verificacoes_orfas",
    "executar_busca_avulsa_async",
    "executar_monitoramento",
    "executar_monitoramento_async",
    "resultado_da_run",
]


class ExecucaoError(RuntimeError):
    """Erro de execução que não vem do motor (catálogo, fontes)."""


class SemFonteAtivaError(ExecucaoError):
    """O monitoramento não tem nenhuma fonte ativa (D101 item 4); nada é gravado (D105 item 5)."""


class CatalogoDesatualizadoError(ExecucaoError):
    """O arquivo da spec ou do schema mudou depois da última sincronização do catálogo.

    Rodar assim gravaria o hash antigo (e a contagem de sumiço, D98, ficaria errada): rode
    ``sincronizar_catalogo_da_vertical`` antes.
    """


def confere_orcamento(
    registro: VerticalRegistrada, parametros: Mapping[str, Any], fontes: Sequence[str] = ()
) -> None:
    """D120 item 5: recusa os parâmetros cujas buscas x páginas passam do orçamento da fonte.

    Para cada spec da vertical (as de ``fontes``, por slug; vazio = todas, ativas ou não), monta
    as buscas como a execução (``prepara_buscas``, com ``params_da_busca``) e compara
    ``requisicoes_previstas`` (buscas x ``pagination.max_pages`` da spec; na OLX, uma busca por
    cidade e tipo com 2 páginas, D121 item 4) com
    ``fetch.rate_limit.max_requests_per_run``. Acima do teto levanta ``ParamsError`` (422 na
    API); assim nenhuma execução agendada nasce condenada a ser parcial. A vertical sem
    ``pasta_specs`` e a spec sem ``search`` não são conferidas.
    """
    if registro.pasta_specs is None:
        return
    for arquivo in registro.fontes:
        spec = load_spec(registro.pasta_specs / arquivo)
        if (fontes and spec.source not in fontes) or spec.search is None:
            continue
        _, buscas = prepara_buscas(spec, parametros, registro)
        previstas = requisicoes_previstas(spec, len(buscas))
        teto = spec.fetch.rate_limit.max_requests_per_run
        if previstas > teto:
            raise ParamsError(
                f"a fonte {spec.source!r} faria {len(buscas)} busca(s) e até {previstas} "
                f"requisições por execução, acima do teto de {teto} (D120, D121): divida em "
                "mais de um monitoramento (menos cidades ou menos tipos em cada)"
            )


def resultado_da_run(slug: str, vertical_slug: str, run: RunResult) -> ResultadoFonte:
    """``RunResult`` -> ``ResultadoFonte``.

    - ``fonte_slug``: ``slug`` do catálogo; ``outcome`` e ``stop_reason``: os da run;
    - ``estatisticas``: ``run.estatisticas(fonte=slug, vertical=vertical_slug)`` inteiro (D63,
      D69, D75), incluindo ``requisicoes``, ``disjuntor`` e ``descartados_por_motivo``;
    - ``itens``: ``run.itens``; ``requisicoes``: ``[r.como_dict() for r in run.requisicoes]``.
    """
    return ResultadoFonte(
        fonte_slug=slug,
        outcome=run.outcome,
        stop_reason=run.stop_reason,
        estatisticas=run.estatisticas(fonte=slug, vertical=vertical_slug),
        itens=run.itens,
        requisicoes=[r.como_dict() for r in run.requisicoes],
    )


async def executar_monitoramento_async(
    conn: sqlite3.Connection,
    monitoramento_id: int,
    *,
    origem: str,
    agora: datetime,
    fetcher: Fetcher | None = None,
    fetcher_por_fonte: Mapping[str, Fetcher] | None = None,
    vertical: VerticalRegistrada | None = None,
    clock: Callable[[], datetime] | None = None,
    max_pages: int | None = None,
    relogio: Relogio | None = None,
    rng: Random | None = None,
    store: HealthStore | None = None,
) -> ResumoVerificacao:
    """Roda o monitoramento e grava a verificação (ver o docstring do módulo).

    ``agora`` é o início da verificação (``iniciada_em``); ``clock`` é o relógio do motor
    (``coletado_em`` dos itens) e do fim da verificação, padrão o horário real em UTC.
    ``fetcher_por_fonte`` (slug -> ``Fetcher``) tem precedência sobre ``fetcher``; sem nenhum
    dos dois, o motor cria o ``CurlCffiFetcher`` da spec (rede real). Sem ``vertical``, ela é
    descoberta pelo entry point (D55). ``max_pages`` sobrescreve o teto da spec.

    ``relogio``, ``rng`` e ``store`` vão ao motor (D106 item 7). Sem ``store``, um
    ``SqliteHealthStore`` novo sobre ``conn`` (o estado de saúde e o ``requisicao_log`` ficam no
    banco); o agendador passa o seu, compartilhado entre os monitoramentos do laço (D107).
    """
    mon = obter_monitoramento(conn, monitoramento_id)
    if mon is None:
        raise LookupError(f"monitoramento {monitoramento_id} não existe")
    fim_de = clock if clock is not None else agora_utc
    if store is None:
        store = SqliteHealthStore(conn, agora=relogio.agora if relogio is not None else None)
    # D105 item 5: sem fonte ativa, nada é gravado (o agendador não enche o banco de `falha`).
    slugs = fontes_do_monitoramento(conn, monitoramento_id)
    linhas = {
        r["slug"]: r
        for r in conn.execute(
            "SELECT f.slug, f.ativa, f.spec_arquivo, f.spec_hash, vt.schema_hash"
            " FROM fonte f JOIN vertical vt ON vt.id = f.vertical_id WHERE vt.id = ?",
            (mon.vertical_id,),
        )
    }
    ativas = [s for s in slugs if linhas[s]["ativa"]]
    if not ativas:
        raise SemFonteAtivaError(f"monitoramento {monitoramento_id}: nenhuma fonte ativa")
    verificacao_id = iniciar_verificacao(conn, monitoramento_id, origem=origem, agora=agora)
    try:
        registro = vertical if vertical is not None else descobrir_vertical(mon.vertical_slug)
        schema = load_vertical(registro.vertical_yaml)
        if schema.vertical != mon.vertical_slug:
            raise ExecucaoError(
                f"a vertical informada é {schema.vertical!r}, "
                f"o monitoramento é de {mon.vertical_slug!r}"
            )
        params: dict[str, Any] = (
            valida_params(registro.modelo_params, mon.parametros)
            if registro.modelo_params is not None
            else dict(mon.parametros)
        )
        if hash_arquivo(registro.vertical_yaml) != linhas[ativas[0]]["schema_hash"]:
            raise CatalogoDesatualizadoError("vertical.yaml mudou depois da sincronização")
        pasta = pasta_de_specs(registro)
        resultados: list[ResultadoFonte] = []
        for slug in ativas:
            caminho = pasta / linhas[slug]["spec_arquivo"]
            if hash_arquivo(caminho) != linhas[slug]["spec_hash"]:
                raise CatalogoDesatualizadoError(
                    f"spec {caminho.name} mudou depois da sincronização"
                )
            run = await executar_fonte(
                load_spec(caminho),
                params,
                vertical=registro,
                fetcher=(fetcher_por_fonte or {}).get(slug, fetcher),
                clock=clock,
                max_pages=max_pages,
                relogio=relogio,
                rng=rng,
                store=store,
            )
            resultados.append(resultado_da_run(slug, schema.vertical, run))
    except BaseException as exc:
        falhar_verificacao(
            conn, verificacao_id, f"{type(exc).__name__}: {exc}", agora=max(fim_de(), agora)
        )
        raise
    return registrar_verificacao(
        conn,
        monitoramento_id,
        resultados,
        origem=origem,
        agora=agora,
        verificacao_id=verificacao_id,
        finalizada_em=max(fim_de(), agora),
    )


def executar_monitoramento(
    conn: sqlite3.Connection,
    monitoramento_id: int,
    *,
    origem: str,
    agora: datetime,
    fetcher: Fetcher | None = None,
    fetcher_por_fonte: Mapping[str, Fetcher] | None = None,
    vertical: VerticalRegistrada | None = None,
    clock: Callable[[], datetime] | None = None,
    max_pages: int | None = None,
    relogio: Relogio | None = None,
    rng: Random | None = None,
    store: HealthStore | None = None,
) -> ResumoVerificacao:
    """Invólucro síncrono de ``executar_monitoramento_async`` (``asyncio.run``)."""
    return asyncio.run(
        executar_monitoramento_async(
            conn,
            monitoramento_id,
            origem=origem,
            agora=agora,
            fetcher=fetcher,
            fetcher_por_fonte=fetcher_por_fonte,
            vertical=vertical,
            clock=clock,
            max_pages=max_pages,
            relogio=relogio,
            rng=rng,
            store=store,
        )
    )


class VerticalForaDoCatalogoError(ExecucaoError, LookupError):
    """A vertical pedida não está no catálogo (rode ``sincronizar``)."""


class FonteForaDaVerticalError(ExecucaoError, LookupError):
    """Fonte pedida que não existe no catálogo ou é de outra vertical."""


async def executar_busca_avulsa_async(
    conn: sqlite3.Connection,
    vertical_slug: str,
    parametros: Mapping[str, Any],
    *,
    fontes: Sequence[str] = (),
    store: HealthStore,
    fetcher: Fetcher | None = None,
    fetcher_por_fonte: Mapping[str, Fetcher] | None = None,
    vertical: VerticalRegistrada | None = None,
    clock: Callable[[], datetime] | None = None,
    max_pages: int | None = None,
    relogio: Relogio | None = None,
    rng: Random | None = None,
) -> list[ResultadoFonte]:
    """Busca avulsa (D111 item 4): roda o motor e devolve os resultados, **sem gravar**
    ofertas nem verificação. Só o ``store`` (o ``HealthStore`` compartilhado do agendador) grava
    a saúde e o ``requisicao_log``.

    As fontes são ``fontes`` (slugs) ou, se vazio, todas as da vertical; sempre só as ativas
    (D101 item 4). Valem as mesmas checagens da execução: ``SemFonteAtivaError`` sem fonte ativa,
    ``ParamsError`` com parâmetros inválidos e ``CatalogoDesatualizadoError`` com spec ou
    ``vertical.yaml`` mudados depois da sincronização. As fontes rodam em sequência.
    """
    linhas = {
        r["slug"]: r
        for r in conn.execute(
            "SELECT f.slug, f.ativa, f.spec_arquivo, f.spec_hash, vt.schema_hash"
            " FROM fonte f JOIN vertical vt ON vt.id = f.vertical_id WHERE vt.slug = ?"
            " ORDER BY f.slug",
            (vertical_slug,),
        )
    }
    existe = conn.execute("SELECT 1 FROM vertical WHERE slug = ?", (vertical_slug,)).fetchone()
    if existe is None:
        raise VerticalForaDoCatalogoError(f"vertical {vertical_slug!r} não está no catálogo")
    desconhecidas = [s for s in fontes if s not in linhas]
    if desconhecidas:
        raise FonteForaDaVerticalError(
            f"fontes fora da vertical {vertical_slug!r}: {', '.join(desconhecidas)}"
        )
    alvo = list(dict.fromkeys(fontes)) or list(linhas)
    ativas = [s for s in alvo if linhas[s]["ativa"]]
    if not ativas:
        raise SemFonteAtivaError(f"vertical {vertical_slug!r}: nenhuma fonte ativa")
    registro = vertical if vertical is not None else descobrir_vertical(vertical_slug)
    schema = load_vertical(registro.vertical_yaml)
    if schema.vertical != vertical_slug:
        raise ExecucaoError(
            f"a vertical informada é {schema.vertical!r}, a pedida é {vertical_slug!r}"
        )
    params: dict[str, Any] = (
        valida_params(registro.modelo_params, parametros)
        if registro.modelo_params is not None
        else dict(parametros)
    )
    if hash_arquivo(registro.vertical_yaml) != linhas[ativas[0]]["schema_hash"]:
        raise CatalogoDesatualizadoError("vertical.yaml mudou depois da sincronização")
    pasta = pasta_de_specs(registro)
    resultados: list[ResultadoFonte] = []
    for slug in ativas:
        caminho = pasta / linhas[slug]["spec_arquivo"]
        if hash_arquivo(caminho) != linhas[slug]["spec_hash"]:
            raise CatalogoDesatualizadoError(f"spec {caminho.name} mudou depois da sincronização")
        run = await executar_fonte(
            load_spec(caminho),
            params,
            vertical=registro,
            fetcher=(fetcher_por_fonte or {}).get(slug, fetcher),
            clock=clock,
            max_pages=max_pages,
            relogio=relogio,
            rng=rng,
            store=store,
        )
        resultados.append(resultado_da_run(slug, schema.vertical, run))
    return resultados
