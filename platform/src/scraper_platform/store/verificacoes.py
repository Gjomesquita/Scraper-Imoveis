"""Registro de uma verificação (D97 a D103): status, contadores, novidade, queda e saúde.

A rede já aconteceu antes (a plataforma recebe ``ResultadoFonte``); aqui só há SQL, numa
transação ``BEGIN IMMEDIATE``. A ``verificacao`` nasce no início da execução, com
``finalizada_em`` nulo (D103, item 3), e é fechada por ``registrar_verificacao``.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from scraper_platform.db.conexao import transacao
from scraper_platform.store.mapeamento import (
    CAMPOS_ATUALIZADOS_NO_LUGAR,
    ItemInvalido,
    ItemMapeado,
    mapear_item,
)
from scraper_platform.store.monitoramentos import OpcoesMonitoramento
from scraper_platform.tempo import iso_z, normaliza_iso_z

ORIGENS = ("agendada", "manual")

#: Desfecho do engine -> ``verificacao.status`` (D97).
STATUS_POR_OUTCOME: Mapping[str, str] = {
    "ok": "ok",
    "ok_empty_verified": "ok",
    "ok_empty_filtered": "ok",
    "partial": "parcial",
    "failed": "falha",
    "skipped_breaker": "pulada",
    "skipped_budget": "pulada",
}

#: Gravidade para "o pior entre as fontes" (D97, D38).
_GRAVIDADE = {"ok": 0, "pulada": 1, "parcial": 2, "falha": 3}

_TIPOS_REQUISICAO = frozenset(
    {
        "ok",
        "network",
        "rate_limited",
        "blocked",
        "server_error",
        "client_error",
        "unexpected_redirect",
        "payload_missing",
        "layout_broken",
    }
)
_ESTADOS_DISJUNTOR = frozenset({"fechado", "aberto", "meio_aberto"})

#: Descartes ``pos:`` que são defeito de dado, não filtro do usuário (D88, D102).
_DEFEITOS_DE_DADO = ("finalidade_conflitante", "tipo_conflitante")


@dataclass(frozen=True)
class ResultadoFonte:
    """O que a execução de uma fonte entrega à plataforma (substitui ``RunResult`` aqui).

    ``estatisticas`` segue a D63/D69/D75 (``n_paginas``, ``itens_brutos``,
    ``descartados_por_motivo``, ``disjuntor``...); ``itens`` estão no formato D51/D52;
    ``requisicoes`` têm os nomes da D69 (``tipo``, ``status_http``, ``duracao_ms``, ``bytes``,
    ``tentativa``, ``espera_s``, ``multiplicador`` e, opcional, ``em``).
    """

    fonte_slug: str
    outcome: str
    stop_reason: str = "completed"
    estatisticas: Mapping[str, Any] = field(default_factory=dict)
    itens: Sequence[Mapping[str, Any]] = ()
    requisicoes: Sequence[Mapping[str, Any]] = ()


@dataclass(frozen=True)
class ResumoVerificacao:
    verificacao_id: int
    status: str
    baseline: bool
    paginas: int
    itens_brutos: int
    itens_validos: int
    itens_filtrados: int
    novos: int
    quedas: int
    reaparecidos: int
    itens_invalidos: int
    itens_duplicados: int
    status_por_fonte: dict[str, str]


def status_da_fonte(outcome: str) -> str:
    try:
        return STATUS_POR_OUTCOME[outcome]
    except KeyError:
        raise ValueError(f"outcome desconhecido: {outcome!r}") from None


def status_agregado(status_por_fonte: Mapping[str, str]) -> str:
    """Pior status entre as fontes; ``ok`` com ``pulada`` vira ``parcial`` (D97, D38)."""
    valores = set(status_por_fonte.values())
    if not valores:
        raise ValueError("nenhuma fonte")
    pior = max(valores, key=lambda s: _GRAVIDADE[s])
    if pior == "pulada" and "ok" in valores:
        return "parcial"
    return pior


def _inteiro(valor: Any) -> int:
    return valor if isinstance(valor, int) and not isinstance(valor, bool) and valor >= 0 else 0


# ---------------------------------------------------------------------------------- ciclo de vida


def iniciar_verificacao(
    conn: sqlite3.Connection, monitoramento_id: int, *, origem: str, agora: datetime
) -> int:
    """Cria a ``verificacao`` no início da execução (D103, item 3).

    Nasce com ``finalizada_em`` nulo e ``status`` ``falha`` provisório: se o processo cair, a
    linha continua dizendo que nada utilizável foi gravado (nunca conta como ``ok``).
    """
    if origem not in ORIGENS:
        raise ValueError(f"origem inválida: {origem!r}")
    with transacao(conn):
        if (
            conn.execute("SELECT 1 FROM monitoramento WHERE id = ?", (monitoramento_id,)).fetchone()
            is None
        ):
            raise LookupError(f"monitoramento {monitoramento_id} não existe")
        cur = conn.execute(
            "INSERT INTO verificacao (monitoramento_id, origem, status, baseline, iniciada_em)"
            " VALUES (?, ?, 'falha', 0, ?)",
            (monitoramento_id, origem, iso_z(agora)),
        )
        return int(cur.lastrowid or 0)


def falhar_verificacao(
    conn: sqlite3.Connection, verificacao_id: int, erro: str, *, agora: datetime
) -> None:
    """Fecha como ``falha`` uma verificação que não chegou a ser registrada (a execução quebrou)."""
    with transacao(conn):
        conn.execute(
            "UPDATE verificacao SET status = 'falha', finalizada_em = ?, erro = ?"
            " WHERE id = ? AND finalizada_em IS NULL",
            (iso_z(agora), erro[:1000], verificacao_id),
        )


def encerrar_verificacoes_orfas(conn: sqlite3.Connection, *, agora: datetime) -> int:
    """Fecha como ``falha`` as verificações sem ``finalizada_em`` (o processo caiu).

    Chame na subida.
    """
    with transacao(conn):
        return conn.execute(
            "UPDATE verificacao SET status = 'falha', finalizada_em = ?,"
            " erro = COALESCE(erro, 'interrompida: o processo caiu antes de terminar')"
            " WHERE finalizada_em IS NULL",
            (iso_z(agora),),
        ).rowcount


# ---------------------------------------------------------------------------------- registro


def registrar_verificacao(
    conn: sqlite3.Connection,
    monitoramento_id: int,
    resultados: Sequence[ResultadoFonte],
    *,
    origem: str,
    agora: datetime,
    verificacao_id: int | None = None,
    finalizada_em: datetime | None = None,
) -> ResumoVerificacao:
    """Persiste o que as fontes devolveram numa transação e fecha a verificação.

    Sem ``verificacao_id``, a verificação é criada aqui (início e fim no mesmo instante
    ``agora``); a integração que executa as fontes deve chamar ``iniciar_verificacao`` antes
    e passar o id. Se a gravação falhar, a transação desfaz tudo e a verificação fica ``falha``.
    """
    if not resultados:
        raise ValueError("resultados vazio: informe ao menos uma fonte")
    slugs = [r.fonte_slug for r in resultados]
    if len(set(slugs)) != len(slugs):
        raise ValueError("fonte repetida em resultados")
    status_por_fonte = {r.fonte_slug: status_da_fonte(r.outcome) for r in resultados}
    for slug in slugs:
        if conn.execute("SELECT 1 FROM fonte WHERE slug = ?", (slug,)).fetchone() is None:
            raise LookupError(f"fonte {slug!r} não está no catálogo")
    if (
        conn.execute("SELECT 1 FROM monitoramento WHERE id = ?", (monitoramento_id,)).fetchone()
        is None
    ):
        raise LookupError(f"monitoramento {monitoramento_id} não existe")
    if verificacao_id is None:
        verificacao_id = iniciar_verificacao(conn, monitoramento_id, origem=origem, agora=agora)
    else:
        dono = conn.execute(
            "SELECT monitoramento_id, finalizada_em FROM verificacao WHERE id = ?",
            (verificacao_id,),
        ).fetchone()
        if dono is None or dono["monitoramento_id"] != monitoramento_id:
            raise LookupError(
                f"verificação {verificacao_id} não é do monitoramento {monitoramento_id}"
            )
        if dono["finalizada_em"] is not None:
            raise ValueError(f"verificação {verificacao_id} já foi finalizada")
    fim = finalizada_em if finalizada_em is not None else agora
    try:
        with transacao(conn):
            return _grava(
                conn, monitoramento_id, verificacao_id, resultados, status_por_fonte, agora, fim
            )
    except BaseException as exc:
        if not conn.in_transaction:
            try:
                falhar_verificacao(conn, verificacao_id, f"{type(exc).__name__}: {exc}", agora=fim)
            except sqlite3.Error:  # pragma: no cover - banco indisponível
                pass
        raise


def _grava(
    conn: sqlite3.Connection,
    mon_id: int,
    vid: int,
    resultados: Sequence[ResultadoFonte],
    status_por_fonte: dict[str, str],
    agora: datetime,
    fim: datetime,
) -> ResumoVerificacao:
    t_fim = iso_z(fim)
    t_agora = iso_z(agora)
    opcoes = OpcoesMonitoramento.de_json(
        conn.execute("SELECT opcoes_json FROM monitoramento WHERE id = ?", (mon_id,)).fetchone()[0]
    )
    status = status_agregado(status_por_fonte)
    ja_ok = (
        conn.execute(
            "SELECT 1 FROM verificacao WHERE monitoramento_id = ? AND status = 'ok' AND id <> ?"
            " LIMIT 1",
            (mon_id, vid),
        ).fetchone()
        is not None
    )
    # D103 item 3: `pulada` não afeta o baseline (nem conta como a primeira `ok`).
    baseline = (not ja_ok) and status != "pulada"

    tipos = {r["slug"]: int(r["id"]) for r in conn.execute("SELECT id, slug FROM tipo_imovel")}
    catalogo = {
        r["slug"]: r
        for r in conn.execute(
            "SELECT f.id, f.slug, f.spec_hash, vt.schema_hash FROM fonte f"
            " JOIN vertical vt ON vt.id = f.vertical_id"
        )
    }
    anterior = conn.execute(
        "SELECT estatisticas_json FROM verificacao WHERE monitoramento_id = ? AND status = 'ok'"
        " AND id < ? AND finalizada_em IS NOT NULL ORDER BY id DESC LIMIT 1",
        (mon_id, vid),
    ).fetchone()
    itens_anteriores: dict[str, int] = {}
    if anterior is not None and anterior[0]:
        itens_anteriores = json.loads(anterior[0]).get("itens_por_fonte", {})

    paginas = itens_brutos = itens_validos = itens_filtrados = 0
    novos = quedas = reaparecidos = 0
    invalidos: dict[str, int] = {}
    duplicados = 0
    conflitantes = dict.fromkeys(_DEFEITOS_DE_DADO, 0)
    fontes_json: dict[str, dict[str, Any]] = {}
    cobertura: dict[str, bool] = {}
    itens_por_fonte: dict[str, int] = {}
    hashes: dict[str, str] = {}

    for res in resultados:
        fonte = catalogo[res.fonte_slug]
        stats = dict(res.estatisticas)
        stats.setdefault("outcome", res.outcome)
        stats.setdefault("stop_reason", res.stop_reason)
        fontes_json[res.fonte_slug] = stats
        paginas += _inteiro(stats.get("n_paginas")) or (
            len(stats["paginas"]) if isinstance(stats.get("paginas"), list) else 0
        )
        itens_brutos += _inteiro(stats.get("itens_brutos"))
        itens_validos += len(res.itens)
        descartes = stats.get("descartados_por_motivo")
        if isinstance(descartes, Mapping):
            for chave, n in descartes.items():
                if not isinstance(chave, str) or not chave.startswith("pos:"):
                    continue
                motivo = chave.removeprefix("pos:")
                if motivo in conflitantes:
                    conflitantes[motivo] += _inteiro(n)
                else:
                    itens_filtrados += _inteiro(n)
        itens_por_fonte[res.fonte_slug] = len(res.itens)
        hashes[res.fonte_slug] = f"{fonte['spec_hash']}:{fonte['schema_hash']}"
        # D98: só `ok` com a busca completa vale como ausência; `ok_empty_filtered` logo depois
        # de uma verificação com itens também não (proteção contra mudança de formato da fonte).
        cobre = status == "ok" and res.stop_reason == "completed"
        if (
            res.outcome == "ok_empty_filtered"
            and _inteiro(itens_anteriores.get(res.fonte_slug)) > 0
        ):
            cobre = False
        cobertura[res.fonte_slug] = cobre

    vistos: set[tuple[str, str]] = set()
    for res in resultados:
        fonte_id = int(catalogo[res.fonte_slug]["id"])
        for bruto in res.itens:
            try:
                item = mapear_item(bruto, fonte_slug=res.fonte_slug, tipos_imovel=tipos)
            except ItemInvalido as exc:
                invalidos[exc.motivo] = invalidos.get(exc.motivo, 0) + 1
                continue
            identidade = (res.fonte_slug, item.codigo_na_fonte)
            if identidade in vistos:  # D100 item 6 / D82: a primeira vence
                duplicados += 1
                continue
            vistos.add(identidade)
            conn.execute("SAVEPOINT item")
            try:
                efeito = _aplica_item(
                    conn,
                    mon_id=mon_id,
                    vid=vid,
                    fonte_id=fonte_id,
                    fonte_slug=res.fonte_slug,
                    item=item,
                    t_padrao=t_agora,
                    baseline=baseline,
                    queda_min_cent=opcoes.queda_min_cent,
                )
            except sqlite3.IntegrityError:
                conn.execute("ROLLBACK TO item")
                conn.execute("RELEASE item")
                invalidos["violacao_do_banco"] = invalidos.get("violacao_do_banco", 0) + 1
                continue
            conn.execute("RELEASE item")
            novos += efeito == "novo"
            quedas += efeito == "queda_preco"
            reaparecidos += efeito == "reaparecido"
        _atualiza_saude(conn, fonte_id, res, t_agora)
        _grava_requisicoes(conn, fonte_id, res, t_agora)

    total_invalidos = sum(invalidos.values())
    estatisticas = {
        "fontes": fontes_json,
        "status_por_fonte": status_por_fonte,
        "itens_invalidos": total_invalidos,
        "itens_invalidos_por_motivo": invalidos,
        "itens_duplicados": duplicados,
        "finalidade_conflitante": conflitantes["finalidade_conflitante"],
        "tipo_conflitante": conflitantes["tipo_conflitante"],
        # Chaves da plataforma, lidas por `listar_sumidos` e pela checagem de reaparição (D98):
        "cobertura_completa": cobertura,
        "itens_por_fonte": itens_por_fonte,
        "hashes": hashes,
    }
    erro = _mensagem_de_erro(resultados)
    conn.execute(
        "UPDATE verificacao SET status = ?, baseline = ?, finalizada_em = ?, paginas = ?,"
        " itens_brutos = ?, itens_validos = ?, itens_filtrados = ?, novos = ?, quedas = ?,"
        " reaparecidos = ?, estatisticas_json = ?, erro = ? WHERE id = ?",
        (
            status,
            int(baseline),
            t_fim,
            paginas,
            itens_brutos,
            itens_validos,
            itens_filtrados,
            novos,
            quedas,
            reaparecidos,
            json.dumps(estatisticas, ensure_ascii=False, default=str),
            erro,
            vid,
        ),
    )
    if status != "pulada":
        conn.execute(
            "UPDATE monitoramento SET ultima_execucao_em = ? WHERE id = ?", (t_fim, mon_id)
        )
    if status == "falha":
        conn.execute(
            "UPDATE monitoramento SET ultima_falha_em = ?, ultima_falha_msg = ? WHERE id = ?",
            (t_fim, erro, mon_id),
        )
    return ResumoVerificacao(
        verificacao_id=vid,
        status=status,
        baseline=baseline,
        paginas=paginas,
        itens_brutos=itens_brutos,
        itens_validos=itens_validos,
        itens_filtrados=itens_filtrados,
        novos=novos,
        quedas=quedas,
        reaparecidos=reaparecidos,
        itens_invalidos=total_invalidos,
        itens_duplicados=duplicados,
        status_por_fonte=status_por_fonte,
    )


def _mensagem_de_erro(resultados: Sequence[ResultadoFonte]) -> str | None:
    partes: list[str] = []
    for r in resultados:
        if status_da_fonte(r.outcome) == "ok":
            continue
        detalhe = ""
        erros = r.estatisticas.get("erros")
        if isinstance(erros, list) and erros:
            detalhe = f": {erros[0]}"
        partes.append(f"{r.fonte_slug} {r.outcome}/{r.stop_reason}{detalhe}")
    return "; ".join(partes)[:1000] or None


# ---------------------------------------------------------------------------------- por item


def _aplica_item(
    conn: sqlite3.Connection,
    *,
    mon_id: int,
    vid: int,
    fonte_id: int,
    fonte_slug: str,
    item: ItemMapeado,
    t_padrao: str,
    baseline: bool,
    queda_min_cent: int,
) -> str | None:
    """Grava um item; devolve o evento gerado (``novo``, ``queda_preco``...) ou nada."""
    t = item.coletado_em or t_padrao
    anuncio_id = int(
        conn.execute(
            "INSERT INTO anuncio (fonte_id, codigo_na_fonte, link, titulo, imagem, primeira_vez,"
            " ultimo_visto) VALUES (?, ?, ?, ?, ?, ?, ?)"
            " ON CONFLICT(fonte_id, codigo_na_fonte) DO UPDATE SET link = excluded.link,"
            " titulo = excluded.titulo, imagem = COALESCE(excluded.imagem, anuncio.imagem),"
            " ultimo_visto = MAX(anuncio.ultimo_visto, excluded.ultimo_visto) RETURNING id",
            (fonte_id, item.codigo_na_fonte, item.link, item.titulo, item.imagem, t, t),
        ).fetchone()[0]
    )
    oferta_id = _aplica_estado(conn, anuncio_id, vid, item, t)

    presenca = conn.execute(
        "SELECT ultima_vez, ultima_verificacao_id, ultima_oferta_id FROM presenca"
        " WHERE monitoramento_id = ? AND anuncio_id = ?",
        (mon_id, anuncio_id),
    ).fetchone()
    if presenca is None:
        conn.execute(
            "INSERT INTO presenca (monitoramento_id, anuncio_id, primeira_vez, ultima_vez,"
            " primeira_verificacao_id, ultima_verificacao_id, ultima_oferta_id)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (mon_id, anuncio_id, t, t, vid, vid, oferta_id),
        )
        if baseline:
            return None
        # D98 item 4: `novo` com `renovado_ha_s > 0` é gravado, mas não notifica.
        dados = (
            {"renovado": True, "renovado_ha_s": item.renovado_ha_s}
            if item.renovado_ha_s is not None and item.renovado_ha_s > 0
            else None
        )
        _evento(conn, mon_id, vid, anuncio_id, "novo", dados, t)
        return "novo"

    marca = conn.execute(
        "SELECT excluido, motivo_exclusao FROM marca_anuncio"
        " WHERE monitoramento_id = ? AND anuncio_id = ?",
        (mon_id, anuncio_id),
    ).fetchone()
    excluido = marca is not None and bool(marca["excluido"])
    efeito: str | None = None
    if (
        excluido
        and marca["motivo_exclusao"] == "encerrado"
        and _houve_ausencia(conn, mon_id, fonte_slug, presenca["ultima_verificacao_id"], vid)
    ):
        conn.execute(
            "UPDATE marca_anuncio SET excluido = 0, excluido_em = NULL, motivo_exclusao = NULL"
            " WHERE monitoramento_id = ? AND anuncio_id = ?",
            (mon_id, anuncio_id),
        )
        _apaga_marca_vazia(conn, mon_id, anuncio_id)
        _evento(conn, mon_id, vid, anuncio_id, "reaparecido", None, t)
        efeito = "reaparecido"  # vence a queda de preço (um aviso por anúncio)
    elif not excluido and not baseline and presenca["ultima_oferta_id"] is not None:
        queda = _detecta_queda(conn, presenca["ultima_oferta_id"], oferta_id, queda_min_cent)
        if queda is not None:
            _evento(conn, mon_id, vid, anuncio_id, "queda_preco", queda, t)
            efeito = "queda_preco"
    conn.execute(
        "UPDATE presenca SET ultima_vez = MAX(ultima_vez, ?), ultima_verificacao_id = ?,"
        " ultima_oferta_id = ? WHERE monitoramento_id = ? AND anuncio_id = ?",
        (t, vid, oferta_id, mon_id, anuncio_id),
    )
    return efeito


def _apaga_marca_vazia(conn: sqlite3.Connection, mon_id: int, anuncio_id: int) -> None:
    conn.execute(
        "DELETE FROM marca_anuncio WHERE monitoramento_id = ? AND anuncio_id = ?"
        " AND favorito = 0 AND excluido = 0",
        (mon_id, anuncio_id),
    )


def _houve_ausencia(
    conn: sqlite3.Connection, mon_id: int, fonte_slug: str, ultima_vid: int, vid: int
) -> bool:
    """Há verificação ``ok`` com busca completa da fonte entre a última vez que o viu e agora."""
    return (
        conn.execute(
            "SELECT 1 FROM verificacao v WHERE v.monitoramento_id = ? AND v.status = 'ok'"
            " AND v.id > ? AND v.id < ?"
            " AND json_extract(v.estatisticas_json, '$.cobertura_completa.\"' || ? || '\"') = 1"
            " LIMIT 1",
            (mon_id, ultima_vid, vid, fonte_slug),
        ).fetchone()
        is not None
    )


def _aplica_estado(
    conn: sqlite3.Connection, anuncio_id: int, vid: int, item: ItemMapeado, t: str
) -> int:
    """Estado global do anúncio (D99): chave igual atualiza no lugar; chave nova abre outra oferta.

    A ordem (fechar a corrente antes de inserir) importa por causa do índice único parcial.
    """
    corrente = conn.execute(
        "SELECT id, chave_estado, visto_ate FROM oferta WHERE anuncio_id = ?"
        " AND substituida_em IS NULL",
        (anuncio_id,),
    ).fetchone()
    o = item.oferta
    if corrente is not None:
        t_ef = max(t, corrente["visto_ate"])  # observação fora de ordem nunca anda para trás
        if corrente["chave_estado"] == item.chave_estado:
            atribuicoes = ", ".join(f"{c} = ?" for c in CAMPOS_ATUALIZADOS_NO_LUGAR)
            conn.execute(
                f"UPDATE oferta SET visto_ate = ?, {atribuicoes} WHERE id = ?",  # noqa: S608
                (t_ef, *(o[c] for c in CAMPOS_ATUALIZADOS_NO_LUGAR), corrente["id"]),
            )
            return int(corrente["id"])
        conn.execute("UPDATE oferta SET substituida_em = ? WHERE id = ?", (t_ef, corrente["id"]))
        t = t_ef
    colunas = [
        *o.keys(),
        "anuncio_id",
        "verificacao_id",
        "vigente_desde",
        "visto_ate",
        "chave_estado",
    ]
    valores = [*o.values(), anuncio_id, vid, t, t, item.chave_estado]
    nomes = ", ".join(colunas)
    marcas = ", ".join("?" for _ in colunas)
    return int(
        conn.execute(
            f"INSERT INTO oferta ({nomes}) VALUES ({marcas})",  # noqa: S608
            valores,
        ).lastrowid
        or 0
    )


def _detecta_queda(
    conn: sqlite3.Connection, anterior_id: int, atual_id: int, minimo_cent: int
) -> dict[str, Any] | None:
    """Queda de preço entre o estado que este monitoramento viu e o atual.

    Só ``preco_venda_cent`` e ``preco_aluguel_cent``; condomínio e IPTU não entram; nulo em
    qualquer lado não compara; queda menor que a tolerância é ruído; alta não notifica.
    """
    if anterior_id == atual_id:
        return None
    antes = conn.execute("SELECT * FROM oferta WHERE id = ?", (anterior_id,)).fetchone()
    depois = conn.execute("SELECT * FROM oferta WHERE id = ?", (atual_id,)).fetchone()
    if antes is None or depois is None:
        return None
    for campo in ("preco_aluguel_cent", "preco_venda_cent"):
        a, b = antes[campo], depois[campo]
        if a is not None and b is not None and a - b >= max(minimo_cent, 1):
            return {"campo": campo.removesuffix("_cent"), "de_cent": a, "para_cent": b}
    return None


def _evento(
    conn: sqlite3.Connection,
    mon_id: int,
    vid: int,
    anuncio_id: int,
    tipo: str,
    dados: Mapping[str, Any] | None,
    t: str,
) -> None:
    conn.execute(
        "INSERT INTO evento (monitoramento_id, verificacao_id, anuncio_id, tipo, dados_json,"
        " criado_em) VALUES (?, ?, ?, ?, ?, ?)",
        (mon_id, vid, anuncio_id, tipo, json.dumps(dados, sort_keys=True) if dados else None, t),
    )


# ---------------------------------------------------------------------------------- saúde e log


def _atualiza_saude(conn: sqlite3.Connection, fonte_id: int, res: ResultadoFonte, t: str) -> None:
    """Resumo de ``fonte_saude`` ao fim da run (D103, item 1); o ``HealthStore`` é da S7."""
    atual = conn.execute("SELECT * FROM fonte_saude WHERE fonte_id = ?", (fonte_id,)).fetchone()
    estado = atual["estado"] if atual else "fechado"
    falhas = atual["falhas_json"] if atual else "{}"
    aberturas = atual["aberturas"] if atual else 0
    aberto_ate = atual["aberto_ate"] if atual else None
    ultimo_tipo = atual["ultimo_tipo"] if atual else None
    ultimo_ok = atual["ultimo_ok_em"] if atual else None
    ultima_falha = atual["ultima_falha_em"] if atual else None

    disjuntor = res.estatisticas.get("disjuntor")
    if isinstance(disjuntor, Mapping):
        novo_estado = disjuntor.get("estado")
        novo_ate = normaliza_iso_z(disjuntor.get("aberto_ate"))
        valido = novo_estado in _ESTADOS_DISJUNTOR and (novo_estado != "aberto" or novo_ate)
        if valido:
            estado, aberto_ate = str(novo_estado), novo_ate
            f = disjuntor.get("falhas")
            falhas = json.dumps(dict(f) if isinstance(f, Mapping) else {}, sort_keys=True)
            aberturas = _inteiro(disjuntor.get("aberturas"))
    for req in reversed(list(res.requisicoes)):
        if req.get("tipo") in _TIPOS_REQUISICAO:
            ultimo_tipo = str(req["tipo"])
            break
    if res.outcome in ("ok", "ok_empty_verified", "ok_empty_filtered"):
        ultimo_ok = t
    elif res.outcome in ("partial", "failed"):
        ultima_falha = t
    conn.execute(
        "INSERT INTO fonte_saude (fonte_id, estado, falhas_json, aberturas, aberto_ate,"
        " ultimo_tipo, ultimo_ok_em, ultima_falha_em, atualizado_em)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)"
        " ON CONFLICT(fonte_id) DO UPDATE SET estado = excluded.estado,"
        " falhas_json = excluded.falhas_json, aberturas = excluded.aberturas,"
        " aberto_ate = excluded.aberto_ate, ultimo_tipo = excluded.ultimo_tipo,"
        " ultimo_ok_em = excluded.ultimo_ok_em, ultima_falha_em = excluded.ultima_falha_em,"
        " atualizado_em = excluded.atualizado_em",
        (fonte_id, estado, falhas, aberturas, aberto_ate, ultimo_tipo, ultimo_ok, ultima_falha, t),
    )


def _grava_requisicoes(
    conn: sqlite3.Connection, fonte_id: int, res: ResultadoFonte, t: str
) -> None:
    for req in res.requisicoes:
        tipo = req.get("tipo")
        tentativa = req.get("tentativa")
        if tipo not in _TIPOS_REQUISICAO or not isinstance(tentativa, int) or tentativa < 1:
            continue
        status_http = req.get("status_http")
        if not (isinstance(status_http, int) and 100 <= status_http <= 599):
            status_http = None
        multiplicador = req.get("multiplicador")
        espera = req.get("espera_s")
        conn.execute(
            "INSERT INTO requisicao_log (em, fonte_id, status_http, tipo, duracao_ms, bytes,"
            " tentativa, espera_s, multiplicador) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                normaliza_iso_z(req.get("em")) or t,
                fonte_id,
                status_http,
                tipo,
                _inteiro(req.get("duracao_ms")) if req.get("duracao_ms") is not None else None,
                _inteiro(req.get("bytes")) if req.get("bytes") is not None else None,
                tentativa,
                float(espera) if isinstance(espera, int | float) and espera >= 0 else None,
                float(multiplicador)
                if isinstance(multiplicador, int | float) and multiplicador > 0
                else None,
            ),
        )
