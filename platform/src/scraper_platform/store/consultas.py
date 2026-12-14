"""Consultas de leitura do produto: sumidos, lista, eventos e histórico de preço."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from scraper_platform.db.conexao import transacao
from scraper_platform.store.monitoramentos import OpcoesMonitoramento
from scraper_platform.tempo import iso_z


@dataclass(frozen=True)
class Sumido:
    anuncio_id: int
    fonte_slug: str
    codigo_na_fonte: str
    titulo: str
    link: str
    ultima_vez: str
    #: Verificações ``ok`` com busca completa depois da última vez que o anúncio foi visto.
    ausencias: int


def listar_sumidos(
    conn: sqlite3.Connection, monitoramento_id: int, n: int | None = None
) -> list[Sumido]:
    """Anúncios do monitoramento ausentes em pelo menos ``n`` verificações (D98), por consulta.

    Conta só verificações ``ok`` cuja busca da fonte cobriu o total (``stop_reason`` ``completed``)
    e que gravaram o mesmo ``spec_hash``/``schema_hash`` que o catálogo tem hoje (mudança de hash
    zera a contagem); ``ok_empty_filtered`` nunca conta (D104 item 3).
    Anúncio excluído não aparece. ``n`` omitido usa ``opcoes_json.sumico_apos`` (padrão 3).
    """
    if n is None:
        linha = conn.execute(
            "SELECT opcoes_json FROM monitoramento WHERE id = ?", (monitoramento_id,)
        ).fetchone()
        if linha is None:
            raise LookupError(f"monitoramento {monitoramento_id} não existe")
        n = OpcoesMonitoramento.de_json(linha[0]).sumico_apos
    if n < 1:
        raise ValueError("n deve ser pelo menos 1")
    consulta = """
        SELECT * FROM (
            SELECT p.anuncio_id, f.slug AS fonte_slug, a.codigo_na_fonte, a.titulo, a.link,
                   p.ultima_vez,
                   (SELECT COUNT(*) FROM verificacao v
                     WHERE v.monitoramento_id = p.monitoramento_id
                       AND v.status = 'ok'
                       AND v.id > p.ultima_verificacao_id
                       AND json_extract(v.estatisticas_json,
                                        '$.cobertura_completa."' || f.slug || '"') = 1
                       AND json_extract(v.estatisticas_json, '$.hashes."' || f.slug || '"')
                           = f.spec_hash || ':' || vt.schema_hash) AS ausencias
              FROM presenca p
              JOIN anuncio a ON a.id = p.anuncio_id
              JOIN fonte f ON f.id = a.fonte_id
              JOIN vertical vt ON vt.id = f.vertical_id
              LEFT JOIN marca_anuncio m
                     ON m.monitoramento_id = p.monitoramento_id AND m.anuncio_id = p.anuncio_id
             WHERE p.monitoramento_id = ? AND COALESCE(m.excluido, 0) = 0
        ) WHERE ausencias >= ? ORDER BY ultima_vez DESC, anuncio_id
    """
    return [
        Sumido(
            anuncio_id=r["anuncio_id"],
            fonte_slug=r["fonte_slug"],
            codigo_na_fonte=r["codigo_na_fonte"],
            titulo=r["titulo"],
            link=r["link"],
            ultima_vez=r["ultima_vez"],
            ausencias=r["ausencias"],
        )
        for r in conn.execute(consulta, (monitoramento_id, n))
    ]


def listar_presencas(
    conn: sqlite3.Connection,
    monitoramento_id: int,
    *,
    incluir_excluidos: bool = False,
    limite: int | None = None,
    deslocamento: int = 0,
) -> list[dict[str, Any]]:
    """Lista do monitoramento com o estado corrente de cada anúncio e as marcas dele.

    Ordem: ``ultima_vez`` decrescente; ``limite`` e ``deslocamento`` paginam (D112 item 6).
    ``tipo_imovel`` sai como o slug da tabela ``tipo_imovel`` (D52), não como o id.
    """
    consulta = """
        SELECT a.id AS anuncio_id, f.slug AS fonte_slug, a.codigo_na_fonte, a.link, a.titulo,
               o.finalidade, o.preco_venda_cent, o.preco_aluguel_cent, o.condominio_cent,
               o.iptu_cent, o.total_mensal_cent, o.total_completo, o.uf, o.cidade, o.bairro,
               t.slug AS tipo_imovel, o.area_m2, o.quartos, o.banheiros, o.vagas,
               p.primeira_vez, p.ultima_vez,
               COALESCE(m.favorito, 0) AS favorito, COALESCE(m.excluido, 0) AS excluido,
               m.motivo_exclusao
          FROM presenca p
          JOIN anuncio a ON a.id = p.anuncio_id
          JOIN fonte f ON f.id = a.fonte_id
          JOIN oferta o ON o.anuncio_id = a.id AND o.substituida_em IS NULL
          LEFT JOIN tipo_imovel t ON t.id = o.tipo_imovel_id
          LEFT JOIN marca_anuncio m
                 ON m.monitoramento_id = p.monitoramento_id AND m.anuncio_id = p.anuncio_id
         WHERE p.monitoramento_id = ?
    """
    if not incluir_excluidos:
        consulta += " AND COALESCE(m.excluido, 0) = 0"
    consulta += " ORDER BY p.ultima_vez DESC, a.id LIMIT ? OFFSET ?"
    args = (monitoramento_id, -1 if limite is None else limite, deslocamento)
    return [dict(r) for r in conn.execute(consulta, args)]


def listar_verificacoes(
    conn: sqlite3.Connection,
    monitoramento_id: int,
    *,
    limite: int | None = None,
    deslocamento: int = 0,
) -> list[dict[str, Any]]:
    """Verificações do monitoramento, da mais recente para a mais antiga (D112 item 7).

    ``estatisticas`` é o ``estatisticas_json`` já lido (ou ``None``).
    """
    consulta = (
        "SELECT id, monitoramento_id, origem, status, baseline, iniciada_em, finalizada_em,"
        " paginas, itens_brutos, itens_validos, itens_filtrados, novos, quedas, reaparecidos,"
        " estatisticas_json, erro FROM verificacao WHERE monitoramento_id = ?"
        " ORDER BY id DESC LIMIT ? OFFSET ?"
    )
    verificacoes = []
    args = (monitoramento_id, -1 if limite is None else limite, deslocamento)
    for r in conn.execute(consulta, args):
        v = dict(r)
        texto = v.pop("estatisticas_json")
        v["estatisticas"] = json.loads(texto) if texto else None
        v["baseline"] = bool(v["baseline"])
        verificacoes.append(v)
    return verificacoes


def listar_eventos(
    conn: sqlite3.Connection, monitoramento_id: int, *, so_nao_vistos: bool = False
) -> list[dict[str, Any]]:
    consulta = (
        "SELECT e.id, e.tipo, e.dados_json, e.criado_em, e.vista_em, e.notificado_em,"
        " e.verificacao_id, e.anuncio_id, a.codigo_na_fonte, a.titulo"
        " FROM evento e JOIN anuncio a ON a.id = e.anuncio_id WHERE e.monitoramento_id = ?"
    )
    if so_nao_vistos:
        consulta += " AND e.vista_em IS NULL"
    consulta += " ORDER BY e.criado_em DESC, e.id DESC"
    eventos = []
    for r in conn.execute(consulta, (monitoramento_id,)):
        evento = dict(r)
        evento["dados"] = json.loads(r["dados_json"]) if r["dados_json"] else None
        eventos.append(evento)
    return eventos


def marcar_eventos_vistos(
    conn: sqlite3.Connection, monitoramento_id: int, *, agora: datetime
) -> int:
    with transacao(conn):
        return conn.execute(
            "UPDATE evento SET vista_em = ? WHERE monitoramento_id = ? AND vista_em IS NULL",
            (iso_z(agora), monitoramento_id),
        ).rowcount


def listar_eventos_para_notificar(
    conn: sqlite3.Connection, monitoramento_id: int | None = None
) -> list[dict[str, Any]]:
    """Fila de push: eventos sem ``notificado_em`` de monitoramentos com ``notificar`` ligado.

    Fica de fora o ``novo`` renovado (``renovado_ha_s > 0``, D98 item 4): o evento é gravado,
    mas não avisa.
    """
    consulta = (
        "SELECT e.id, e.monitoramento_id, e.tipo, e.dados_json, e.criado_em, e.anuncio_id"
        " FROM evento e JOIN monitoramento m ON m.id = e.monitoramento_id"
        " WHERE e.notificado_em IS NULL AND m.notificar = 1"
        " AND NOT (e.tipo = 'novo' AND COALESCE(json_extract(e.dados_json, '$.renovado'), 0) = 1)"
    )
    args: tuple[Any, ...] = ()
    if monitoramento_id is not None:
        consulta += " AND e.monitoramento_id = ?"
        args = (monitoramento_id,)
    return [dict(r) for r in conn.execute(consulta + " ORDER BY e.criado_em, e.id", args)]


def marcar_notificados(
    conn: sqlite3.Connection, evento_ids: Sequence[int], *, agora: datetime
) -> int:
    with transacao(conn):
        total = 0
        for evento_id in evento_ids:
            total += conn.execute(
                "UPDATE evento SET notificado_em = ? WHERE id = ? AND notificado_em IS NULL",
                (iso_z(agora), evento_id),
            ).rowcount
        return total


def historico_ofertas(conn: sqlite3.Connection, anuncio_id: int) -> list[dict[str, Any]]:
    """Um estado por linha e o que mudou em relação ao anterior.

    ``mudanca``: ``inicial``, ``preco``, ``custos`` ou ``outro``.
    """
    consulta = """
        WITH h AS (
            SELECT o.*, ROW_NUMBER() OVER w AS n,
                   LAG(preco_venda_cent) OVER w AS pv0, LAG(preco_aluguel_cent) OVER w AS pa0,
                   LAG(condominio_cent) OVER w AS co0, LAG(iptu_cent) OVER w AS ip0
              FROM oferta o WHERE o.anuncio_id = ?
            WINDOW w AS (ORDER BY o.vigente_desde, o.id)
        )
        SELECT id, vigente_desde, visto_ate, substituida_em, preco_venda_cent, preco_aluguel_cent,
               condominio_cent, iptu_cent, total_mensal_cent, preco_anterior_fonte_cent,
               CASE WHEN n = 1 THEN 'inicial'
                    WHEN preco_venda_cent IS NOT pv0 OR preco_aluguel_cent IS NOT pa0 THEN 'preco'
                    WHEN condominio_cent IS NOT co0 OR iptu_cent IS NOT ip0 THEN 'custos'
                    ELSE 'outro' END AS mudanca
          FROM h ORDER BY vigente_desde, id
    """
    return [dict(r) for r in conn.execute(consulta, (anuncio_id,))]
