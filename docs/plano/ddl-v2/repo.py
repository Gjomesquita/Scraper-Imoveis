"""Implementacao de referencia (pseudocodigo testado) das regras de dominio do S3.

Somente stdlib. Nada aqui acessa a rede.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import unicodedata
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from typing import Any, Optional

# --------------------------------------------------------------------------- conexao / migracao


def abrir(path: str, somente_leitura: bool = False) -> sqlite3.Connection:
    """Uma conexao por contexto (escritor unico ou leitor curto). isolation_level=None: transacoes manuais."""
    conn = sqlite3.connect(path, isolation_level=None, timeout=5.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=5000")
    if somente_leitura:
        conn.execute("PRAGMA query_only=ON")
    return conn


_MIG_RE = re.compile(r"^(\d{4})_([a-z0-9_]+)\.sql$")


class MigracaoErro(RuntimeError):
    pass


def listar_migracoes(diretorio: Path) -> list[tuple[int, str, Path]]:
    achadas = []
    for p in sorted(diretorio.glob("*.sql")):
        m = _MIG_RE.match(p.name)
        if not m:
            raise MigracaoErro(f"nome de migracao invalido: {p.name}")
        achadas.append((int(m.group(1)), m.group(2), p))
    for i, (v, _, p) in enumerate(achadas, start=1):
        if v != i:
            raise MigracaoErro(f"numeracao com buraco ou duplicada em {p.name} (esperado {i:04d})")
    return achadas


def migrar(conn: sqlite3.Connection, diretorio: Path, agora: str, db_path: Optional[str] = None) -> list[int]:
    """Aplica migracoes pendentes, cada uma atomica (DDL e transacional no SQLite). So para frente."""
    conn.execute(
        "CREATE TABLE IF NOT EXISTS schema_version (versao INTEGER PRIMARY KEY, nome TEXT NOT NULL, "
        "checksum TEXT NOT NULL, aplicado_em TEXT NOT NULL) STRICT"
    )
    aplicadas = {r["versao"]: r["checksum"] for r in conn.execute("SELECT versao, checksum FROM schema_version")}
    migracoes = listar_migracoes(diretorio)
    conhecidas = {v for v, _, _ in migracoes}
    if aplicadas and max(aplicadas) > max(conhecidas):
        raise MigracaoErro("banco mais novo que o codigo (downgrade nao suportado)")
    novas = []
    for versao, nome, arq in migracoes:
        sql = arq.read_text(encoding="utf-8")
        chk = hashlib.sha256(sql.encode("utf-8")).hexdigest()
        if versao in aplicadas:
            if aplicadas[versao] != chk:
                raise MigracaoErro(f"migracao {versao:04d} ja aplicada foi editada (checksum diferente)")
            continue
        bak = f"{db_path}.pre-{versao:04d}.bak" if db_path else None
        if bak and aplicadas and not os.path.exists(bak):  # backup antes de migrar banco com historico; reaproveita se ja existe
            conn.execute("VACUUM INTO ?", (bak,))
        script = (
            "BEGIN IMMEDIATE;\n" + sql + "\n"
            f"INSERT INTO schema_version (versao, nome, checksum, aplicado_em) "
            f"VALUES ({versao}, '{nome}', '{chk}', '{agora}');\nCOMMIT;"
        )
        try:
            conn.executescript(script)
        except Exception as e:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise MigracaoErro(f"falha na migracao {versao:04d}: {e}") from e
        novas.append(versao)
    return novas


# --------------------------------------------------------------------------- normalizacao


def cent(v: Any) -> Optional[int]:
    """Reais (float/str) -> centavos inteiros, sem erro de ponto flutuante."""
    if v is None or v == "":
        return None
    return int((Decimal(str(v)) * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def _txt(v: Any) -> Optional[str]:
    if v is None:
        return None
    s = unicodedata.normalize("NFC", " ".join(str(v).split()))
    return s or None


# ids do lookup tipo_imovel (semeado na migracao 0001). A spec da fonte devolve o slug do enum.
TIPO_IMOVEL_ID = {"apartamento": 1, "casa": 2, "terreno": 3, "comercial": 4, "outro": 5}


def _z(v: Optional[str]) -> Optional[str]:
    """ISO com offset (2026-12-04T10:00:00+00:00) -> UTC com Z; o banco exige o formato Z."""
    if not v:
        return None
    from datetime import datetime, timezone
    return datetime.fromisoformat(v).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def normalizar_item(it: dict) -> dict:
    """Item do JSONL da vertical (formato poc2) -> linha de oferta + dados do anuncio."""
    pv, pa = cent(it.get("preco_venda")), cent(it.get("preco_aluguel"))
    # D32: finalidade vem do campo estruturado da fonte (listingCategoryId), nao dos precos. O item so preenche o
    # preco da propria finalidade; categoria desconhecida = os dois precos nulos.
    fin = it.get("finalidade")
    if fin not in ("venda", "aluguel"):
        fin, pv, pa = None, None, None
    elif fin == "venda":
        pa = None
    else:
        pv = None
    a = it.get("atributos") or {}
    # D39: atributo da spec sem coluna propria (ex.: tipo_imovel_bruto, o texto original da fonte) vai para atributos_json.
    extras = {k: v for k, v in a.items() if k not in _ATRIBUTOS_COM_COLUNA and v is not None}
    extras.update({k: v for k, v in (it.get("extras") or {}).items() if v is not None})
    o = {
        "finalidade": fin,
        "preco_venda_cent": pv,
        "preco_aluguel_cent": pa,
        "condominio_cent": cent(a.get("condominio")),
        "iptu_cent": cent(a.get("iptu")),
        "preco_anterior_fonte_cent": cent(it.get("preco_anterior_fonte")),
        "tipo_imovel_id": TIPO_IMOVEL_ID.get(a.get("tipo_imovel")),
        "area_m2": None if a.get("area_m2") is None else round(float(a["area_m2"]), 2),
        "quartos": a.get("quartos"),
        "banheiros": a.get("banheiros"),
        "vagas": a.get("vagas"),
        "uf": _txt(it.get("uf")),
        "cidade": _txt(it.get("cidade")),
        "bairro": _txt(it.get("bairro")),
        "localizacao_texto": _txt(it.get("localizacao")),
        "destaque_fonte": int(bool(it.get("destaque_fonte"))),
        "destaque_imobiliario": int(bool(it.get("destaque_imobiliario"))),
        "fixado_topo": int(bool(it.get("fixado_topo"))),
        "profissional": None if it.get("profissional") is None else int(bool(it["profissional"])),
        "anunciado_em": _z(it.get("anunciado_em")),
        "atributos_json": json.dumps(extras, sort_keys=True, ensure_ascii=False) if extras else None,
    }
    return o


_ATRIBUTOS_COM_COLUNA = frozenset({"condominio", "iptu", "tipo_imovel", "area_m2", "quartos", "banheiros", "vagas"})


# campos que definem "o estado mudou". Flags de destaque, oldPrice (derivado), titulo, imagem, link: fora.
_CAMPOS_ESTADO = (
    "finalidade", "preco_venda_cent", "preco_aluguel_cent", "condominio_cent", "iptu_cent", "tipo_imovel_id",
    "area_m2", "quartos", "banheiros", "vagas", "uf", "cidade", "bairro",
)


def chave_estado(o: dict) -> str:
    return json.dumps([o[c] for c in _CAMPOS_ESTADO], ensure_ascii=False, separators=(",", ":"))


# --------------------------------------------------------------------------- regras


def detectar_queda(prev: Optional[sqlite3.Row], cur: sqlite3.Row, min_cent: int) -> Optional[dict]:
    """Queda de preco entre dois estados. Compara SO preco_venda e preco_aluguel (o preco anunciado).

    - condominio e iptu NAO entram (flutuacao de custo nao e queda de preco; fica no historico)
    - nulo em qualquer lado nao compara (preco que some/volta nao e queda)
    - tolerancia: queda minima de min_cent (padrao R$ 1,00); diferenca menor e ruido
    - so queda notifica; alta fica no historico
    """
    if prev is None:
        return None
    for campo in ("preco_aluguel_cent", "preco_venda_cent"):
        a, b = prev[campo], cur[campo]
        if a is not None and b is not None and a - b >= max(min_cent, 1):
            return {"campo": campo.removesuffix("_cent"), "de_cent": a, "para_cent": b}
    return None


def _agora_utc_z(s: str) -> str:
    return s


def _aplicar_estado(conn, anuncio_id: int, o: dict, t: str, vid: int) -> tuple[int, bool]:
    """Estado global do anuncio: igual -> avanca visto_ate; diferente -> fecha o corrente e abre outro.
    A ordem (UPDATE antes do INSERT) importa por causa do indice unico parcial."""
    chave = chave_estado(o)
    cur = conn.execute("SELECT id, chave_estado FROM oferta WHERE anuncio_id=? AND substituida_em IS NULL", (anuncio_id,)).fetchone()
    flags = (o["destaque_fonte"], o["destaque_imobiliario"], o["fixado_topo"], o["profissional"], o["preco_anterior_fonte_cent"])
    if cur and cur["chave_estado"] == chave:
        conn.execute(
            "UPDATE oferta SET visto_ate=?, destaque_fonte=?, destaque_imobiliario=?, fixado_topo=?, profissional=?, "
            "preco_anterior_fonte_cent=? WHERE id=?", (t, *flags, cur["id"]))
        return cur["id"], False
    if cur:
        conn.execute("UPDATE oferta SET substituida_em=? WHERE id=?", (t, cur["id"]))
    cols = list(o.keys()) + ["anuncio_id", "verificacao_id", "vigente_desde", "visto_ate", "chave_estado"]
    vals = list(o.values()) + [anuncio_id, vid, t, t, chave]
    cur2 = conn.execute(f"INSERT INTO oferta ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})", vals)
    return cur2.lastrowid, True


def _fonte_id(conn, slug: str) -> int:
    """Fonte tem de existir no catalogo (sincronizado das specs). Fonte desconhecida = erro, nao anuncio solto."""
    r = conn.execute("SELECT id FROM fonte WHERE slug=?", (slug,)).fetchone()
    if r is None:
        raise LookupError(f"fonte {slug!r} nao esta no catalogo")
    return r["id"]


def sincronizar_catalogo(conn, t: str, vertical: dict, dominio_host: str, fonte: dict) -> int:
    """Upsert de vertical, dominio e fonte a partir do que a spec declara; devolve fonte.id.
    spec_hash diferente => atualiza a linha (a mudanca de spec fica rastreavel por atualizado_em)."""
    conn.execute("INSERT INTO vertical (slug, nome, schema_versao, schema_hash, criado_em, atualizado_em) VALUES (?,?,?,?,?,?) "
                 "ON CONFLICT(slug) DO UPDATE SET nome=excluded.nome, schema_versao=excluded.schema_versao, "
                 "schema_hash=excluded.schema_hash, atualizado_em=excluded.atualizado_em",
                 (vertical["slug"], vertical["nome"], vertical["schema_versao"], vertical["schema_hash"], t, t))
    conn.execute("INSERT INTO dominio (host, atualizado_em) VALUES (?,?) ON CONFLICT(host) DO NOTHING", (dominio_host, t))
    conn.execute("INSERT INTO fonte (slug, vertical_id, dominio_id, nome, url_base, spec_arquivo, spec_hash, robots_policy, "
                 "spec_verificada_em, criado_em, atualizado_em) "
                 "VALUES (?, (SELECT id FROM vertical WHERE slug=?), (SELECT id FROM dominio WHERE host=?), ?,?,?,?,?,?,?,?) "
                 "ON CONFLICT(slug) DO UPDATE SET nome=excluded.nome, url_base=excluded.url_base, spec_arquivo=excluded.spec_arquivo, "
                 "spec_hash=excluded.spec_hash, robots_policy=excluded.robots_policy, "
                 "spec_verificada_em=excluded.spec_verificada_em, atualizado_em=excluded.atualizado_em",
                 (fonte["slug"], vertical["slug"], dominio_host, fonte["nome"], fonte["url_base"], fonte["spec_arquivo"],
                  fonte["spec_hash"], fonte.get("robots_policy", "strict"), fonte.get("spec_verificada_em"), t, t))
    return conn.execute("SELECT id FROM fonte WHERE slug=?", (fonte["slug"],)).fetchone()["id"]


def registrar_verificacao(conn, monitoramento_id: int, itens: list[dict], t: str, *, status: str = "ok",
                          origem: str = "agendada", paginas: int = 1, itens_brutos: Optional[int] = None,
                          itens_filtrados: int = 0, erro: Optional[str] = None) -> dict:
    """Persiste uma verificacao numa transacao unica. A rede ja aconteceu antes; aqui so ha SQL (ms)."""
    conn.execute("BEGIN IMMEDIATE")  # trava de escrita ANTES de qualquer leitura
    try:
        mon = conn.execute("SELECT id, opcoes_json FROM monitoramento WHERE id=?", (monitoramento_id,)).fetchone()
        if mon is None:
            raise LookupError(f"monitoramento {monitoramento_id} nao existe")
        min_cent = json.loads(mon["opcoes_json"]).get("queda_min_cent", 100)
        # baseline: ate a primeira verificacao 'ok' do monitoramento (inclusive ela)
        ja_ok = conn.execute("SELECT 1 FROM verificacao WHERE monitoramento_id=? AND status='ok' LIMIT 1",
                             (monitoramento_id,)).fetchone()
        baseline = 0 if ja_ok else 1
        if status == "falha":
            baseline = 0
        vid = conn.execute(
            "INSERT INTO verificacao (monitoramento_id, origem, status, baseline, iniciada_em, paginas, itens_brutos, "
            "itens_validos, itens_filtrados, erro) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (monitoramento_id, origem, status, baseline, t, paginas,
             itens_brutos if itens_brutos is not None else len(itens), len(itens), itens_filtrados, erro)).lastrowid

        # mesmo anuncio duas vezes na verificacao = uma observacao (a ultima vence)
        unicos: dict[tuple[int, str], dict] = {}
        for it in itens:
            unicos[(_fonte_id(conn, it["fonte"]), str(it["id"]))] = it

        novos = quedas = reaparecidos = 0
        for (fonte_id, codigo), it in unicos.items():
            # 1) anuncio: identidade (fonte, fonte_id); link/titulo/imagem sao atualizados no lugar
            conn.execute(
                "INSERT INTO anuncio (fonte_id, codigo_na_fonte, link, titulo, imagem, primeira_vez, ultimo_visto) "
                "VALUES (?,?,?,?,?,?,?) ON CONFLICT(fonte_id, codigo_na_fonte) DO UPDATE SET "
                "link=excluded.link, titulo=excluded.titulo, imagem=COALESCE(excluded.imagem, anuncio.imagem), "
                "ultimo_visto=excluded.ultimo_visto",
                (fonte_id, codigo, it["link"], it["titulo"], it.get("imagem"), t, t))
            anuncio_id = conn.execute("SELECT id FROM anuncio WHERE fonte_id=? AND codigo_na_fonte=?", (fonte_id, codigo)).fetchone()["id"]
            # 2) estado global
            o = normalizar_item(it)
            oferta_id, _ = _aplicar_estado(conn, anuncio_id, o, t, vid)
            cur = conn.execute("SELECT * FROM oferta WHERE id=?", (oferta_id,)).fetchone()
            # 3) presenca / novidade / reaparecimento / queda
            p = conn.execute("SELECT * FROM presenca WHERE monitoramento_id=? AND anuncio_id=?",
                             (monitoramento_id, anuncio_id)).fetchone()
            if p is None:
                conn.execute(
                    "INSERT INTO presenca (monitoramento_id, anuncio_id, primeira_vez, ultima_vez, primeira_verificacao_id, "
                    "ultima_verificacao_id, ultima_oferta_id) VALUES (?,?,?,?,?,?,?)",
                    (monitoramento_id, anuncio_id, t, t, vid, vid, oferta_id))
                if not baseline:
                    _evento(conn, monitoramento_id, vid, anuncio_id, "novo", None, t)
                    novos += 1
                continue
            marca = conn.execute("SELECT excluido, motivo_exclusao FROM marca_anuncio WHERE monitoramento_id=? AND anuncio_id=?",
                                 (monitoramento_id, anuncio_id)).fetchone()
            excluido = bool(marca and marca["excluido"])
            reaparecido = False
            if excluido and marca["motivo_exclusao"] == "encerrado":
                # reaparece = houve verificacao 'ok' deste monitoramento DEPOIS da ultima vez que o viu e antes desta
                gap = conn.execute(
                    "SELECT 1 FROM verificacao WHERE monitoramento_id=? AND status='ok' AND id>? AND id<? LIMIT 1",
                    (monitoramento_id, p["ultima_verificacao_id"], vid)).fetchone()
                if gap:
                    conn.execute("UPDATE marca_anuncio SET excluido=0, excluido_em=NULL, motivo_exclusao=NULL "
                                 "WHERE monitoramento_id=? AND anuncio_id=?", (monitoramento_id, anuncio_id))
                    _evento(conn, monitoramento_id, vid, anuncio_id, "reaparecido", None, t)
                    reaparecidos += 1
                    reaparecido = True
            if not reaparecido and not excluido and not baseline:
                prev = conn.execute("SELECT * FROM oferta WHERE id=?", (p["ultima_oferta_id"],)).fetchone() if p["ultima_oferta_id"] else None
                q = detectar_queda(prev, cur, min_cent)
                if q:
                    _evento(conn, monitoramento_id, vid, anuncio_id, "queda_preco", q, t)
                    quedas += 1
            conn.execute("UPDATE presenca SET ultima_vez=?, ultima_verificacao_id=?, ultima_oferta_id=? "
                         "WHERE monitoramento_id=? AND anuncio_id=?", (t, vid, oferta_id, monitoramento_id, anuncio_id))
        conn.execute("UPDATE verificacao SET finalizada_em=?, novos=?, quedas=?, reaparecidos=? WHERE id=?",
                     (t, novos, quedas, reaparecidos, vid))
        conn.execute("UPDATE monitoramento SET ultima_execucao_em=? WHERE id=?", (t, monitoramento_id))
        conn.execute("COMMIT")
        return {"verificacao_id": vid, "baseline": bool(baseline), "novos": novos, "quedas": quedas, "reaparecidos": reaparecidos}
    except BaseException:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise


def _evento(conn, mon, vid, anuncio_id, tipo, dados, t):
    conn.execute("INSERT INTO evento (monitoramento_id, verificacao_id, anuncio_id, tipo, dados_json, criado_em) VALUES (?,?,?,?,?,?)",
                 (mon, vid, anuncio_id, tipo, json.dumps(dados) if dados else None, t))


# --------------------------------------------------------------------------- marcacoes


def marcar_favorito(conn, mon: int, anuncio_id: int, valor: bool, t: str) -> None:
    conn.execute(
        "INSERT INTO marca_anuncio (monitoramento_id, anuncio_id, favorito, favorito_em) VALUES (?,?,?,?) "
        "ON CONFLICT(monitoramento_id, anuncio_id) DO UPDATE SET favorito=excluded.favorito, favorito_em=excluded.favorito_em",
        (mon, anuncio_id, int(valor), t if valor else None))


def marcar_exclusao(conn, mon: int, anuncio_id: int, valor: bool, t: str, motivo: str = "encerrado") -> None:
    conn.execute(
        "INSERT INTO marca_anuncio (monitoramento_id, anuncio_id, excluido, excluido_em, motivo_exclusao) VALUES (?,?,?,?,?) "
        "ON CONFLICT(monitoramento_id, anuncio_id) DO UPDATE SET excluido=excluded.excluido, "
        "excluido_em=excluded.excluido_em, motivo_exclusao=excluded.motivo_exclusao",
        (mon, anuncio_id, int(valor), t if valor else None, motivo if valor else None))


# --------------------------------------------------------------------------- consultas (SQL puro)

SQL_LISTA = """
SELECT a.id, f.slug AS fonte, a.codigo_na_fonte AS fonte_id, a.link, a.titulo, o.finalidade, o.preco_venda_cent, o.preco_aluguel_cent,
       o.condominio_cent, o.iptu_cent, o.total_mensal_cent, o.cidade, o.bairro,
       p.primeira_vez, p.ultima_vez,
       COALESCE(m.favorito, 0) AS favorito
FROM presenca p
JOIN anuncio a ON a.id = p.anuncio_id
JOIN fonte   f ON f.id = a.fonte_id
JOIN oferta  o ON o.anuncio_id = a.id AND o.substituida_em IS NULL
LEFT JOIN marca_anuncio m ON m.monitoramento_id = p.monitoramento_id AND m.anuncio_id = p.anuncio_id
WHERE p.monitoramento_id = :mon
  AND COALESCE(m.excluido, 0) = 0
  AND (:finalidade IS NULL OR o.finalidade = :finalidade)
  AND (:total_max IS NULL OR o.total_mensal_cent <= :total_max)
ORDER BY p.ultima_vez DESC, a.id
LIMIT :limite
"""

# anuncios que sumiram: nao vistos nas ultimas :n verificacoes 'ok' do monitoramento (e nao excluidos)
SQL_SUMIDOS = """
SELECT p.anuncio_id, p.ultima_vez
FROM presenca p
LEFT JOIN marca_anuncio m ON m.monitoramento_id = p.monitoramento_id AND m.anuncio_id = p.anuncio_id
WHERE p.monitoramento_id = :mon
  AND COALESCE(m.excluido, 0) = 0
  AND (SELECT COUNT(*) FROM verificacao v
        WHERE v.monitoramento_id = p.monitoramento_id AND v.status = 'ok' AND v.id > p.ultima_verificacao_id) >= :n
ORDER BY p.ultima_vez DESC
"""

SQL_NOVIDADES = """
SELECT e.id, e.tipo, e.dados_json, e.criado_em, a.codigo_na_fonte AS fonte_id, a.titulo
FROM evento e JOIN anuncio a ON a.id = e.anuncio_id
WHERE e.monitoramento_id = :mon AND e.vista_em IS NULL
ORDER BY e.criado_em DESC, e.id DESC
"""

# historico de preco: uma linha por estado, classificando o que mudou em relacao ao estado anterior
SQL_HISTORICO = """
WITH h AS (
  SELECT o.*,
         ROW_NUMBER() OVER w AS n,
         LAG(preco_venda_cent)   OVER w AS pv0,
         LAG(preco_aluguel_cent) OVER w AS pa0,
         LAG(condominio_cent)    OVER w AS co0,
         LAG(iptu_cent)          OVER w AS ip0
  FROM oferta o WHERE o.anuncio_id = :anuncio
  WINDOW w AS (ORDER BY o.vigente_desde, o.id)
)
SELECT vigente_desde, visto_ate, preco_venda_cent, preco_aluguel_cent, condominio_cent, iptu_cent, total_mensal_cent,
       preco_anterior_fonte_cent,
       CASE WHEN n = 1 THEN 'inicial'
            WHEN preco_venda_cent IS NOT pv0 OR preco_aluguel_cent IS NOT pa0 THEN 'preco'
            WHEN condominio_cent IS NOT co0 OR iptu_cent IS NOT ip0 THEN 'custos'
            ELSE 'outro' END AS mudanca
FROM h ORDER BY vigente_desde, id
"""

# anuncio visto em quais monitoramentos + visto por ultimo
SQL_VISTO_POR_ULTIMO = """
SELECT p.monitoramento_id, p.primeira_vez, p.ultima_vez FROM presenca p WHERE p.anuncio_id = :anuncio
"""


# retencao: anuncios nao vistos desde :corte e sem favorito em nenhum monitoramento (cascata leva oferta, presenca, eventos)
SQL_RETENCAO_ANUNCIOS = """
DELETE FROM anuncio
WHERE ultimo_visto < :corte
  AND NOT EXISTS (SELECT 1 FROM marca_anuncio m WHERE m.anuncio_id = anuncio.id AND m.favorito = 1)
"""
# eventos ja vistos ha mais de :corte
SQL_RETENCAO_EVENTOS = "DELETE FROM evento WHERE vista_em IS NOT NULL AND vista_em < :corte"
