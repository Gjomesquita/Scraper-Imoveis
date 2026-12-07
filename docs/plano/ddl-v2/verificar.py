"""Verificacao do S3: cria o DDL, carrega as saidas poc2/out/*.jsonl e prova as regras.

Uso: python -X utf8 verificar.py [--sim DIAS]
Nao faz requisicao de rede. Le apenas arquivos locais do plano (somente leitura).
"""
from __future__ import annotations

import copy
import json
import os
import sqlite3
import sys
import tempfile
import threading
import time
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
import repo  # noqa: E402

PLANO = Path(r"D:\Desenv\Projetos\Scraper-seacher\Plan v1")
sys.path.insert(0, str(PLANO / "poc2"))
import poc2  # noqa: E402  (so para ler o payload das fixtures locais: flags e oldPrice)

MIG = HERE / "migrations"
FALHAS: list[str] = []
TOTAL = 0


def ok(cond: bool, msg: str) -> None:
    global TOTAL
    TOTAL += 1
    print(("  [OK]   " if cond else "  [FALHA] ") + msg)
    if not cond:
        FALHAS.append(msg)


def secao(t: str) -> None:
    print(f"\n=== {t} ===")


# ------------------------------------------------------------------ dados reais (jsonl + fixtures)
FIX = {
    "A_path_chrome": PLANO / "poc1/fixtures/A_path_chrome.html",
    "D_query_pagina2": PLANO / "poc1/fixtures/D_query_pagina2.html",
    "poc3_venda_casas": PLANO / "poc3/fixtures/venda_casas.html",
    "poc3_venda_geral": PLANO / "poc3/fixtures/venda_geral.html",
    "poc3_aluguel_apartamentos": PLANO / "poc3/fixtures/aluguel_apartamentos.html",
    "poc3_venda_apartamentos": PLANO / "poc3/fixtures/venda_apartamentos.html",
}


def carregar(nome: str) -> list[dict]:
    itens = [json.loads(l) for l in (PLANO / "poc2/out" / f"{nome}.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    if nome in FIX:  # enriquece com flags e oldPrice do payload bruto (a spec da PoC-2 ainda nao os extrai)
        raw = {str(a["listId"]): a for a in poc2.items_array(poc2.rsc_text(FIX[nome].read_text(encoding="utf-8")), "ads") if a.get("listId")}
        for it in itens:
            r = raw.get(it["id"])
            if r:
                it["destaque_fonte"] = r.get("isFeatured") is True
                it["destaque_imobiliario"] = r.get("hasRealEstateHighlight") is True
                it["fixado_topo"] = r.get("fixedOnTop") is True
                it["preco_anterior_fonte"] = poc2.NORMALIZERS["money_br"](r["oldPrice"]) if r.get("oldPrice") else None
    return itens


SHA = "a" * 64


def catalogo(conn) -> None:
    """Sincroniza o catalogo (vertical, dominio, fontes) como a plataforma faria a partir das specs."""
    t = "2026-12-04T00:00:00Z"
    v = dict(slug="imoveis", nome="Imoveis", schema_versao=1, schema_hash=SHA)
    for slug in ("olx-imoveis", "outra-fonte"):
        repo.sincronizar_catalogo(conn, t, v, "www.olx.com.br" if slug == "olx-imoveis" else "outro.example.com",
                                  dict(slug=slug, nome=slug, url_base="https://www.olx.com.br/imoveis", spec_arquivo=f"fontes/{slug}.yaml",
                                       spec_hash=SHA, robots_policy="ignore" if slug == "olx-imoveis" else "strict",
                                       spec_verificada_em="2026-12-03"))


def novo_banco(path: str = ":memory:") -> sqlite3.Connection:
    conn = repo.abrir(path)
    repo.migrar(conn, MIG, "2026-12-04T00:00:00Z")
    catalogo(conn)
    return conn


def criar_mon(conn, titulo="Aluguel SP", opcoes=None) -> int:
    return conn.execute(
        "INSERT INTO monitoramento (vertical_id, titulo, frequencia_min, parametros_json, opcoes_json, criado_em, atualizado_em) "
        "VALUES ((SELECT id FROM vertical WHERE slug='imoveis'), ?, 60, '{\"finalidade\":\"aluguel\"}', ?, '2026-12-04T00:00:00Z', '2026-12-04T00:00:00Z')",
        (titulo, json.dumps(opcoes or {}))).lastrowid


def q(conn, sql, **p):
    return conn.execute(sql, p).fetchall()


def T(n: int) -> str:
    return f"2026-12-04T{n:02d}:00:00Z"


# =================================================================================================
def main(sim_dias: int = 0) -> None:
    A = carregar("A_path_chrome")
    D = carregar("D_query_pagina2")
    VC = carregar("poc3_venda_casas")
    print(f"python {sys.version.split()[0]}, sqlite {sqlite3.sqlite_version}; itens: A={len(A)} D={len(D)} venda_casas={len(VC)}")

    # ---------------------------------------------------------------------------- DDL
    secao("1. DDL: aplica 0001 e inspeciona")
    conn = novo_banco()
    tabelas = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
    idx = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='index' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
    print("  tabelas:", ", ".join(tabelas))
    print("  indices:", ", ".join(idx))
    ok(len(tabelas) == 16, f"16 tabelas criadas ({len(tabelas)}): 9 do S3 + vertical, dominio, fonte, fonte_saude, requisicao_log, monitoramento_fonte, tipo_imovel")
    ok(conn.execute("PRAGMA foreign_key_check").fetchall() == [], "foreign_key_check vazio")
    ok(conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok", "integrity_check ok")
    ok(conn.execute("PRAGMA journal_mode").fetchone()[0] in ("wal", "memory"), "journal_mode=WAL (em arquivo; memoria em :memory:)")

    # ---------------------------------------------------------------------------- restricoes
    secao("1b. CHECKs e restricoes (D19/D18)")
    c2 = novo_banco()
    mon = criar_mon(c2)
    c2.execute("INSERT INTO anuncio (fonte_id,codigo_na_fonte,link,titulo,primeira_vez,ultimo_visto) VALUES (1,'1','l','t','2026-01-01T00:00:00Z','2026-01-01T00:00:00Z')")

    def ins(**kw):
        base = dict(anuncio_id=1, vigente_desde="2026-01-01T00:00:00Z", visto_ate="2026-01-01T00:00:00Z", chave_estado="[]")
        base.update(kw)
        cols = ",".join(base)
        c2.execute(f"INSERT INTO oferta ({cols}) VALUES ({','.join('?' * len(base))})", list(base.values()))

    def rejeita(msg, **kw):
        try:
            ins(**kw)
            ok(False, msg + " (deveria falhar)")
        except sqlite3.IntegrityError:
            ok(True, msg)
            return
        c2.execute("DELETE FROM oferta")

    rejeita("preco_venda sem finalidade e rejeitado", preco_venda_cent=100)
    rejeita("preco_aluguel com finalidade='venda' e rejeitado", finalidade="venda", preco_aluguel_cent=100)
    rejeita("finalidade='ambas' nao existe mais (D32)", finalidade="ambas")
    rejeita("preco negativo e rejeitado", finalidade="venda", preco_venda_cent=-1)
    rejeita("finalidade invalida e rejeitada", finalidade="troca")
    ins(finalidade=None)
    ok(True, "oferta sem finalidade e sem preco e aceita (ex.: 'aluguel de quartos' da PoC-2)")
    c2.execute("DELETE FROM oferta")
    ins(finalidade="aluguel", preco_aluguel_cent=100000, condominio_cent=0, iptu_cent=None, chave_estado="a", substituida_em="2026-01-02T00:00:00Z")
    ins(finalidade="aluguel", preco_aluguel_cent=100000, condominio_cent=None, iptu_cent=None, chave_estado="b")
    r = c2.execute("SELECT condominio_cent, total_mensal_cent, total_completo FROM oferta ORDER BY id").fetchall()
    ok(r[0]["condominio_cent"] == 0 and r[1]["condominio_cent"] is None, "condominio 0 e diferente de ausente (NULL)")
    ok(r[0]["total_mensal_cent"] == 100000 and r[0]["total_completo"] == 0, "total_mensal = aluguel + condominio(0) + iptu ausente(0); total_completo=0 (iptu ausente)")
    try:
        ins(finalidade="aluguel", preco_aluguel_cent=1, chave_estado="c")
        ok(False, "segunda oferta corrente do mesmo anuncio deveria falhar")
    except sqlite3.IntegrityError:
        ok(True, "indice unico parcial: no maximo uma oferta corrente por anuncio")
    c2.execute("DELETE FROM oferta")
    ins(finalidade="venda", preco_venda_cent=50000000)
    r = c2.execute("SELECT total_mensal_cent, total_completo FROM oferta").fetchone()
    ok(r[0] is None and r[1] is None, "venda: total_mensal e total_completo sao NULL (D19)")
    try:
        c2.execute("INSERT INTO anuncio (fonte_id,codigo_na_fonte,link,titulo,primeira_vez,ultimo_visto) VALUES (1,'1','l2','t','2026-01-01T00:00:00Z','2026-01-01T00:00:00Z')")
        ok(False, "(fonte_id, codigo_na_fonte) duplicado deveria falhar")
    except sqlite3.IntegrityError:
        ok(True, "UNIQUE(fonte_id, codigo_na_fonte) impede anuncio duplicado")
    try:
        c2.execute("INSERT INTO monitoramento (vertical_id,titulo,frequencia_min,parametros_json,criado_em,atualizado_em) VALUES (1,'x',60,'[1]','2026-01-01T00:00:00Z','2026-01-01T00:00:00Z')")
        ok(False, "parametros_json que nao e objeto deveria falhar")
    except sqlite3.IntegrityError:
        ok(True, "parametros_json precisa ser um objeto JSON valido")

    # ---------------------------------------------------------------------------- cenario principal
    secao("2. Cenario principal: dados reais (A = 50 anuncios de aluguel, D = pagina 2)")
    conn = novo_banco()
    M1, M2 = criar_mon(conn, "M1 aluguel"), criar_mon(conn, "M2 venda casas")
    ids_A = [it["id"] for it in A]
    novosD = [it for it in D if it["id"] not in set(ids_A)][:10]
    print(f"  D tem {len([i for i in D if i['id'] in set(ids_A)])} ids em comum com A; usando {len(novosD)} novos de D")

    # V1: baseline
    r1 = repo.registrar_verificacao(conn, M1, A, T(1))
    ok(r1["baseline"] and r1["novos"] == 0, "V1 de M1 e baseline: 0 novidades")
    ok(conn.execute("SELECT COUNT(*) FROM presenca WHERE monitoramento_id=?", (M1,)).fetchone()[0] == 50, "50 presencas")
    ok(conn.execute("SELECT COUNT(*) FROM evento").fetchone()[0] == 0, "nenhum evento na baseline")
    # D19: total_mensal gerado == total_mensal calculado pelo extrator da PoC-2 (round(...,2))
    divergentes = 0
    for it in A:
        row = conn.execute("SELECT o.total_mensal_cent FROM oferta o JOIN anuncio a ON a.id=o.anuncio_id WHERE a.codigo_na_fonte=?", (it["id"],)).fetchone()
        esp = repo.cent(it["total_mensal"]) if it.get("total_mensal") is not None else None
        if row["total_mensal_cent"] != esp:
            divergentes += 1
    ok(divergentes == 0, f"coluna gerada total_mensal_cent == total_mensal da PoC-2 nos 50 itens (divergentes={divergentes})")
    mixed = next(i for i in A if i["id"] == "1558336549")
    row = conn.execute("SELECT o.finalidade, o.preco_venda_cent, o.preco_aluguel_cent, o.condominio_cent FROM oferta o JOIN anuncio a ON a.id=o.anuncio_id WHERE a.codigo_na_fonte='1558336549'").fetchone()
    ok(tuple(row) == ("aluguel", None, 849600, 0), f"anuncio 'venda ou aluguel' do titulo: payload so tem o aluguel -> {tuple(row)}; condominio 0 preservado")
    sem_fin = [i for i in A if i["finalidade"] is None]
    ok(len(sem_fin) == 0, "D32: com listingCategoryId todos os 50 itens de A tem finalidade (antes, 1 ficava sem pelo prefixo do tipo)")
    sem_tipo = conn.execute("SELECT COUNT(*) FROM oferta WHERE tipo_imovel_id IS NULL").fetchone()[0]
    tipos = {r[0]: r[1] for r in conn.execute("SELECT t.slug, COUNT(*) FROM oferta o JOIN tipo_imovel t ON t.id=o.tipo_imovel_id GROUP BY t.slug")}
    ok(sem_tipo == 1 and set(tipos) <= {"apartamento", "casa", "outro"} and sum(tipos.values()) == 49, f"tipo_imovel vira enum com FK: {tipos}; 1 item sem tipo na fonte fica NULL (sem chute)")
    bruto = [r[0] for r in conn.execute("SELECT json_extract(atributos_json,'$.tipo_imovel_bruto') FROM oferta WHERE tipo_imovel_id IS NOT NULL")]
    ok(len(bruto) == 49 and all(b and b.lower().startswith(("aluguel", "venda")) for b in bruto), f"D39: texto original do tipo guardado em atributos_json.tipo_imovel_bruto nos 49 itens com tipo (ex.: {bruto[0]!r})")
    ok(conn.execute("SELECT COUNT(*) FROM oferta WHERE tipo_imovel_id IS NULL AND json_extract(atributos_json,'$.tipo_imovel_bruto') IS NOT NULL").fetchone()[0] == 0, "D39: item sem tipo na fonte nao ganha tipo_imovel_bruto inventado")

    # V2: queda, custos, ruido, link novo, flag, novos, ausente
    A2 = copy.deepcopy(A)
    X, Y, W, Z, F, E, L, FL, G, ANC = (A2[1], A2[2], A2[3], A2[4], A2[5], A2[6], A2[7], A2[8], A2[9], A2[10])
    X["preco_aluguel"] -= 200            # queda R$ 200 -> evento
    Y["atributos"]["condominio"] += 100  # so condominio -> estado novo, SEM evento
    W["preco_aluguel"] -= 0.50           # R$ 0,50 < tolerancia R$ 1 -> estado novo, SEM evento
    L["link"] = L["link"].replace("apartamento", "apto-novo-slug", 1) if "apartamento" in L["link"] else L["link"] + "-novo-slug"
    FL["destaque_fonte"] = True
    A2 = [i for i in A2 if i["id"] != Z["id"]] + novosD
    r2 = repo.registrar_verificacao(conn, M1, A2, T(2))
    ok(not r2["baseline"] and r2["novos"] == 10, f"V2: {r2['novos']} novidades (exatamente os 10 ids novos de D)")
    ok(r2["quedas"] == 1, "V2: 1 queda (X caiu R$ 200); Y (so condominio) e W (R$ 0,50) nao geram evento")
    ev = q(conn, repo.SQL_NOVIDADES, mon=M1)
    ok({e["fonte_id"] for e in ev if e["tipo"] == "novo"} == {i["id"] for i in novosD}, "novidades = anuncios de D que nao estavam em A")
    qd = [e for e in ev if e["tipo"] == "queda_preco"][0]
    ok(qd["fonte_id"] == X["id"] and json.loads(qd["dados_json"]) == {"campo": "preco_aluguel", "de_cent": repo.cent(A[1]["preco_aluguel"]), "para_cent": repo.cent(A[1]["preco_aluguel"]) - 20000},
       f"evento de queda com de/para em centavos: {qd['dados_json']}")
    n_of = conn.execute("SELECT COUNT(*) FROM oferta").fetchone()[0]
    ok(n_of == 50 + 3 + 10, f"oferta: 50 + 3 estados novos (X,Y,W) + 10 novos = {n_of} (nao ha linha por verificacao)")
    ok(conn.execute("SELECT destaque_fonte FROM oferta o JOIN anuncio a ON a.id=o.anuncio_id WHERE a.codigo_na_fonte=? AND o.substituida_em IS NULL", (FL["id"],)).fetchone()[0] == 1,
       "flag de destaque atualizada sem criar estado novo (destaque nao e mudanca de preco nem novidade)")
    ok(conn.execute("SELECT COUNT(*) FROM anuncio WHERE codigo_na_fonte=?", (L["id"],)).fetchone()[0] == 1 and
       conn.execute("SELECT link FROM anuncio WHERE codigo_na_fonte=?", (L["id"],)).fetchone()[0] == L["link"],
       "mudanca de link: mesmo anuncio (fonte, listId), link atualizado no lugar")

    # historico de preco de X, Y, W
    for nome, it, esperado in (("X (queda)", X, ["inicial", "preco"]), ("Y (condominio)", Y, ["inicial", "custos"]), ("W (R$ 0,50)", W, ["inicial", "preco"])):
        aid = conn.execute("SELECT id FROM anuncio WHERE codigo_na_fonte=?", (it["id"],)).fetchone()[0]
        h = q(conn, repo.SQL_HISTORICO, anuncio=aid)
        ok([x["mudanca"] for x in h] == esperado, f"historico {nome}: {[x['mudanca'] for x in h]}; aluguel(cent)={[x['preco_aluguel_cent'] for x in h]} total={[x['total_mensal_cent'] for x in h]}")
    hX = q(conn, repo.SQL_HISTORICO, anuncio=conn.execute("SELECT id FROM anuncio WHERE codigo_na_fonte=?", (X["id"],)).fetchone()[0])
    ok(hX[0]["visto_ate"] == T(1) and hX[1]["vigente_desde"] == T(2), "periodo: ate T1 valia o preco A; a partir de T2 o preco B (intervalo nao observado explicito)")

    # marcacoes do usuario depois de V2 (E e F ainda estao na lista; G descartado)
    idm = lambda it: conn.execute("SELECT id FROM anuncio WHERE codigo_na_fonte=?", (it["id"],)).fetchone()[0]
    repo.marcar_exclusao(conn, M1, idm(E), True, T(2) + "", "encerrado")
    repo.marcar_exclusao(conn, M1, idm(F), True, T(2) + "", "encerrado")
    repo.marcar_exclusao(conn, M1, idm(G), True, T(2) + "", "descartado")
    repo.marcar_favorito(conn, M1, idm(ANC), True, T(2))

    # M2: baseline com casas a venda; depois M2 ve ANC (que M1 ja conhece) com preco menor
    r = repo.registrar_verificacao(conn, M2, VC, T(3))
    ok(r["baseline"] and r["novos"] == 0, "M2 tem baseline propria (nao herda a do M1): novo monitoramento nao inunda de novidades")

    # V3 de M1: sem F (ausente), sem Z; E presente; G ausente. Antes dele, uma falha e uma parcial.
    rf = repo.registrar_verificacao(conn, M1, [], T(4), status="falha", erro="HTTP 403")
    rp = repo.registrar_verificacao(conn, M1, A2[:5], T(4), status="parcial")
    A3 = [i for i in A2 if i["id"] not in (F["id"], G["id"])]
    r3 = repo.registrar_verificacao(conn, M1, A3, T(5))
    ok(r3["novos"] == 0 and r3["reaparecidos"] == 0, "V3: sem novidades; E (excluido e ainda listado) NAO reaparece")
    ok(conn.execute("SELECT excluido FROM marca_anuncio WHERE anuncio_id=? AND monitoramento_id=?", (idm(E), M1)).fetchone()[0] == 1,
       "E segue excluido: nao houve verificacao 'ok' sem ele entre as vistas")
    s3 = {r["anuncio_id"] for r in q(conn, repo.SQL_SUMIDOS, mon=M1, n=3)}
    s2 = {r["anuncio_id"] for r in q(conn, repo.SQL_SUMIDOS, mon=M1, n=2)}
    ok(idm(Z) in s2 and idm(Z) not in s3, "apos V3: Z ausente em 2 verificacoes ok -> 'sumiu' com N=2, ainda nao com N=3 (falha e parcial nao contam)")

    # M2 V2: inclui ANC com preco R$ 500 menor (estado novo criado por M2) + novidade propria
    ANC_low = copy.deepcopy(ANC)
    ANC_low["preco_aluguel"] -= 500
    r = repo.registrar_verificacao(conn, M2, VC + [ANC_low], T(6))
    ok(r["novos"] == 1 and r["quedas"] == 0, "M2 V2: ANC e novidade em M2 (primeira vez NESTE monitoramento) mesmo ja existindo no sistema")
    ev1 = q(conn, "SELECT e.tipo FROM evento e JOIN anuncio a ON a.id=e.anuncio_id WHERE a.codigo_na_fonte=? AND e.monitoramento_id=?", p1 := ANC["id"], M1) if False else \
        conn.execute("SELECT e.tipo FROM evento e JOIN anuncio a ON a.id=e.anuncio_id WHERE a.codigo_na_fonte=? AND e.monitoramento_id=? AND e.tipo='novo'", (ANC["id"], M1)).fetchall()
    ok(len(ev1) == 0, "ANC nao e novidade em M1 (ja estava la desde a baseline): novidade e POR monitoramento")
    ok(conn.execute("SELECT COUNT(*) FROM anuncio WHERE codigo_na_fonte=?", (ANC["id"],)).fetchone()[0] == 1 and
       conn.execute("SELECT COUNT(*) FROM presenca WHERE anuncio_id=?", (idm(ANC),)).fetchone()[0] == 2, "1 anuncio, 2 presencas (M1 e M2)")

    # V4 de M1: F volta, ANC com preco reduzido (visto antes por M2), G volta, Z segue ausente
    A4 = [copy.deepcopy(i) for i in A2 if i["id"] != Z["id"]]
    for i in A4:
        if i["id"] == ANC["id"]:
            i["preco_aluguel"] -= 500
    r4 = repo.registrar_verificacao(conn, M1, A4, T(7))
    ok(r4["reaparecidos"] == 1, "V4: F (encerrado, ausente em V3, voltou) reaparece")
    ok(conn.execute("SELECT excluido FROM marca_anuncio WHERE anuncio_id=? AND monitoramento_id=?", (idm(F), M1)).fetchone()[0] == 0, "exclusao de F foi desfeita")
    ok(conn.execute("SELECT excluido FROM marca_anuncio WHERE anuncio_id=? AND monitoramento_id=?", (idm(G), M1)).fetchone()[0] == 1, "G ('descartado') nao reaparece mesmo ausente e de volta")
    ok(conn.execute("SELECT excluido FROM marca_anuncio WHERE anuncio_id=? AND monitoramento_id=?", (idm(E), M1)).fetchone()[0] == 1, "E continua excluido (nunca saiu da lista)")
    q4 = [e for e in q(conn, repo.SQL_NOVIDADES, mon=M1) if e["tipo"] == "queda_preco" and e["fonte_id"] == ANC["id"]]
    ok(len(q4) == 1, "queda de ANC chega a M1 mesmo tendo sido gravada antes por M2 (base da comparacao = ultima oferta vista por M1)")
    s3b = {r["anuncio_id"] for r in q(conn, repo.SQL_SUMIDOS, mon=M1, n=3)}
    ok(s3b == {idm(Z)}, f"apos V4: unico 'sumido' (N=3) e Z; F e G voltaram")
    lv = conn.execute("SELECT primeira_vez, ultima_vez FROM presenca WHERE anuncio_id=? AND monitoramento_id=?", (idm(Z), M1)).fetchone()
    ok(tuple(lv) == (T(1), T(1)), f"'visto pela ultima vez' de Z em M1 = {lv['ultima_vez']} (primeira_vez {lv['primeira_vez']})")

    # lista do monitoramento: exclui E e G, mostra F, favorito
    lista = q(conn, repo.SQL_LISTA, mon=M1, finalidade=None, total_max=None, limite=500)
    ids_lista = {r["fonte_id"] for r in lista}
    ok(E["id"] not in ids_lista and G["id"] not in ids_lista and F["id"] in ids_lista, f"lista de M1 ({len(lista)}): oculta excluidos, mostra o reaparecido")
    ok([r["favorito"] for r in lista if r["fonte_id"] == ANC["id"]] == [1], "favorito escopado por monitoramento")
    ok(conn.execute("SELECT COUNT(*) FROM marca_anuncio WHERE monitoramento_id=? AND anuncio_id=? AND favorito=1", (M2, idm(ANC))).fetchone()[0] == 0, "favorito de M1 nao vale em M2")
    lt = q(conn, repo.SQL_LISTA, mon=M1, finalidade="aluguel", total_max=500000, limite=500)
    ok(all(r["total_mensal_cent"] <= 500000 for r in lt) and 0 < len(lt) < len(lista), f"filtro total mensal <= R$ 5.000: {len(lt)} de {len(lista)}")

    # excluir anuncio pelo usuario nao apaga historico
    ok(conn.execute("SELECT COUNT(*) FROM oferta WHERE anuncio_id=?", (idm(E),)).fetchone()[0] >= 1, "exclusao nao apaga oferta/historico")

    # idempotencia: repetir a mesma verificacao nao cria ofertas nem eventos
    n_of0 = conn.execute("SELECT COUNT(*) FROM oferta").fetchone()[0]
    n_ev0 = conn.execute("SELECT COUNT(*) FROM evento").fetchone()[0]
    rr = repo.registrar_verificacao(conn, M1, A4, T(8))
    ok(conn.execute("SELECT COUNT(*) FROM oferta").fetchone()[0] == n_of0 and conn.execute("SELECT COUNT(*) FROM evento").fetchone()[0] == n_ev0 and rr["quedas"] == 0,
       "verificacao sem mudanca: 0 linhas novas em oferta, 0 eventos")
    # duplicata dentro da mesma verificacao
    dup = copy.deepcopy(A4[0])
    rd = repo.registrar_verificacao(conn, M1, A4 + [dup], T(9))
    ok(rd["novos"] == 0 and rd["quedas"] == 0, "anuncio duplicado na mesma verificacao conta uma vez")

    # novidade/vista
    n_nv = conn.execute("SELECT COUNT(*) FROM evento WHERE monitoramento_id=? AND vista_em IS NULL", (M1,)).fetchone()[0]
    conn.execute("UPDATE evento SET vista_em=? WHERE monitoramento_id=?", (T(10), M1))
    ok(n_nv > 0 and conn.execute("SELECT COUNT(*) FROM evento WHERE monitoramento_id=? AND vista_em IS NULL", (M1,)).fetchone()[0] == 0, f"marcar como vistas ({n_nv} eventos) nao altera historico")

    # cascata: apagar M2 nao apaga anuncios nem ofertas (globais)
    n_an = conn.execute("SELECT COUNT(*) FROM anuncio").fetchone()[0]
    conn.execute("DELETE FROM monitoramento WHERE id=?", (M2,))
    ok(conn.execute("SELECT COUNT(*) FROM anuncio").fetchone()[0] == n_an and conn.execute("SELECT COUNT(*) FROM presenca WHERE monitoramento_id=?", (M2,)).fetchone()[0] == 0
       and conn.execute("SELECT COUNT(*) FROM verificacao WHERE monitoramento_id=?", (M2,)).fetchone()[0] == 0,
       "apagar monitoramento: presenca/verificacao/eventos/marcas caem em cascata; anuncio e oferta ficam")

    # ---------------------------------------------------------------------------- finalidade (D32)
    secao("3. Finalidade pelo campo estruturado (D32): dois anuncios, sem 'ambas'")
    c3 = novo_banco()
    mA, mV = criar_mon(c3, "aluguel"), criar_mon(c3, "compra")
    base = copy.deepcopy(A[0])
    base["id"] = "999000001"
    base.update(finalidade="venda", preco_venda=2000000.0, preco_aluguel=None)  # sintetico: um anuncio de venda
    alug = copy.deepcopy(A[0])
    alug["id"] = "999000002"                                                    # o MESMO imovel anunciado para aluguel: outro listId
    for mid in (mA, mV):
        repo.registrar_verificacao(c3, mid, [], T(1))
    repo.registrar_verificacao(c3, mA, [base, alug], T(2))
    repo.registrar_verificacao(c3, mV, [base, alug], T(2))
    ofs = {r[0]: tuple(r[1:]) for r in c3.execute("SELECT a.codigo_na_fonte, o.finalidade, o.preco_venda_cent, o.preco_aluguel_cent FROM oferta o JOIN anuncio a ON a.id=o.anuncio_id")}
    ok(ofs["999000001"] == ("venda", 200000000, None) and ofs["999000002"][0] == "aluguel" and ofs["999000002"][1] is None,
       f"venda e aluguel do mesmo imovel = dois anuncios, um preco cada -> {ofs}")
    mista = copy.deepcopy(base)
    mista.update(id="999000003", preco_aluguel=1000.0)                          # payload incoerente: finalidade manda
    repo.registrar_verificacao(c3, mV, [mista], T(3))
    ok(c3.execute("SELECT preco_aluguel_cent FROM oferta o JOIN anuncio a ON a.id=o.anuncio_id WHERE a.codigo_na_fonte='999000003'").fetchone()[0] is None,
       "item com os dois precos: o preco da outra finalidade e descartado (a finalidade vem do listingCategoryId)")
    sem = copy.deepcopy(base)
    sem.update(id="999000004", finalidade=None)
    repo.registrar_verificacao(c3, mV, [sem], T(4))
    ok(tuple(c3.execute("SELECT finalidade, preco_venda_cent, preco_aluguel_cent FROM oferta o JOIN anuncio a ON a.id=o.anuncio_id WHERE a.codigo_na_fonte='999000004'").fetchone()) == (None, None, None),
       "categoria desconhecida: finalidade e precos nulos (sem chute)")
    la = q(c3, repo.SQL_LISTA, mon=mA, finalidade="aluguel", total_max=None, limite=10)
    lv = q(c3, repo.SQL_LISTA, mon=mV, finalidade="venda", total_max=None, limite=10)
    ok(all(r["finalidade"] == "aluguel" for r in la) and all(r["finalidade"] == "venda" for r in lv) and len(lv) >= 2, "filtros de aluguel e de compra separam os dois anuncios")
    base2 = copy.deepcopy(base)
    base2["preco_venda"] = 1900000.0
    r = repo.registrar_verificacao(c3, mV, [base2], T(5))
    ok(r["quedas"] == 1, "queda do preco de venda e detectada no campo certo")

    # ---------------------------------------------------------------------------- identidade
    secao("4. Identidade: listId por fonte, link muda, outra fonte, chave de similaridade reservada")
    c4 = novo_banco()
    m = criar_mon(c4)
    it = copy.deepcopy(A[0])
    repo.registrar_verificacao(c4, m, [it], T(1))
    it2 = copy.deepcopy(it)
    it2["link"] += "-slug-novo"
    it2["titulo"] = "titulo editado"
    repo.registrar_verificacao(c4, m, [it2], T(2))
    it3 = copy.deepcopy(it)
    it3["fonte"] = "outra-fonte"  # mesmo id numerico em outra fonte nao colide
    repo.registrar_verificacao(c4, m, [it3], T(3))
    ok(c4.execute("SELECT COUNT(*) FROM anuncio").fetchone()[0] == 2, "mesmo fonte_id em fontes diferentes = anuncios diferentes; mesmo (fonte, listId) com link/titulo novos = o mesmo")
    ok(c4.execute("SELECT link FROM anuncio WHERE fonte_id=(SELECT id FROM fonte WHERE slug='olx-imoveis')").fetchone()[0].endswith("-slug-novo"), "link atualizado no lugar")
    ok(c4.execute("SELECT COUNT(*) FROM oferta WHERE anuncio_id=(SELECT a.id FROM anuncio a JOIN fonte f ON f.id=a.fonte_id WHERE f.slug='olx-imoveis')").fetchone()[0] == 1, "mudar link/titulo nao cria estado de oferta (nao e dado, D18)")
    ok(c4.execute("SELECT chave_similaridade FROM anuncio").fetchone()[0] is None, "chave_similaridade reservada, sempre NULL no MVP")
    # ids de A sao unicos e terminam o link (verificado nas fixtures)
    ok(all(i["link"].endswith(i["id"]) for i in A + D), "nos 100 itens de A e D o listId e o sufixo do link")

    # ---------------------------------------------------------------------------- baseline parcial
    secao("5. Baseline com execucao parcial e primeira execucao falha")
    c5 = novo_banco()
    m = criar_mon(c5)
    r = repo.registrar_verificacao(c5, m, A[:20], T(1), status="parcial")
    ok(r["baseline"], "1a execucao parcial e baseline")
    r = repo.registrar_verificacao(c5, m, A, T(2))
    ok(r["baseline"] and r["novos"] == 0, "2a execucao (1a 'ok') ainda e baseline: 30 anuncios da pagina 3 nao viram 'novos'")
    r = repo.registrar_verificacao(c5, m, A + D[:3], T(3))
    ok(not r["baseline"], "3a execucao ja gera novidades")

    # ---------------------------------------------------------------------------- planos de consulta
    secao("6. EXPLAIN QUERY PLAN (indices justificados pelas consultas)")
    consultas = {
        "upsert/identidade (anuncio por fonte+listId)": ("SELECT id FROM anuncio WHERE fonte_id=? AND codigo_na_fonte=?", (1, "1")),
        "oferta corrente do anuncio": ("SELECT id, chave_estado FROM oferta WHERE anuncio_id=? AND substituida_em IS NULL", (1,)),
        "presenca (novidade)": ("SELECT * FROM presenca WHERE monitoramento_id=? AND anuncio_id=?", (1, 1)),
        "lista do monitoramento": (repo.SQL_LISTA, dict(mon=1, finalidade="aluguel", total_max=500000, limite=50)),
        "sumidos": (repo.SQL_SUMIDOS, dict(mon=1, n=3)),
        "novidades nao vistas": (repo.SQL_NOVIDADES, dict(mon=1)),
        "historico de preco": (repo.SQL_HISTORICO, dict(anuncio=1)),
        "gap de reaparecimento": ("SELECT 1 FROM verificacao WHERE monitoramento_id=? AND status='ok' AND id>? AND id<? LIMIT 1", (1, 1, 9)),
        "eventos pendentes de push": ("SELECT * FROM evento WHERE notificado_em IS NULL ORDER BY criado_em LIMIT 50", ()),
        "retencao: anuncios nao vistos": ("SELECT id FROM anuncio WHERE ultimo_visto < ?", ("2026-01-01",)),
        "favoritos do monitoramento": ("SELECT anuncio_id FROM marca_anuncio WHERE monitoramento_id=? AND favorito=1", (1,)),
    }
    for nome, (sql, params) in consultas.items():
        plano = [r["detail"] for r in conn.execute("EXPLAIN QUERY PLAN " + sql, params)]
        # SCAN de CTE/subconsulta materializada (h, subquery-N) varre o resultado ja filtrado por indice, nao a tabela
        full_scan = [d for d in plano if d.startswith("SCAN") and "USING" not in d and not d.startswith("SCAN h") and "(subquery" not in d]
        print(f"  - {nome}:")
        for d in plano:
            print(f"      {d}")
        ok(not full_scan, f"sem varredura completa: {nome}" + (f" -> {full_scan}" if full_scan else ""))

    # ---------------------------------------------------------------------------- retencao
    secao("6b. Politica de retencao")
    c6 = novo_banco()
    m = criar_mon(c6)
    velhos = [copy.deepcopy(i) for i in A[:6]]
    repo.registrar_verificacao(c6, m, velhos, "2025-01-01T00:00:00Z")           # baseline antiga
    repo.registrar_verificacao(c6, m, A[:2], "2025-01-02T00:00:00Z")            # so 2 continuam sendo vistos
    repo.registrar_verificacao(c6, m, A[:2] + [copy.deepcopy(A[10])], "2026-12-01T00:00:00Z")
    aid = lambda it: c6.execute("SELECT id FROM anuncio WHERE codigo_na_fonte=?", (it["id"],)).fetchone()[0]
    repo.marcar_favorito(c6, m, aid(A[3]), True, "2025-01-01T00:00:00Z")        # favorito antigo e sumido: fica
    c6.execute("UPDATE evento SET vista_em='2025-02-01T00:00:00Z'")
    n0 = c6.execute("SELECT COUNT(*) FROM anuncio").fetchone()[0]
    c6.execute(repo.SQL_RETENCAO_ANUNCIOS, {"corte": "2026-01-01T00:00:00Z"})
    c6.execute(repo.SQL_RETENCAO_EVENTOS, {"corte": "2026-06-01T00:00:00Z"})
    restantes = {r[0] for r in c6.execute("SELECT codigo_na_fonte FROM anuncio")}
    ok(n0 == 7 and restantes == {A[0]["id"], A[1]["id"], A[3]["id"], A[10]["id"]}, f"retencao apaga 3 anuncios sumidos ha > 1 ano e mantem o favorito: {len(restantes)} de {n0}")
    ok(c6.execute("SELECT COUNT(*) FROM oferta WHERE anuncio_id NOT IN (SELECT id FROM anuncio)").fetchone()[0] == 0 and
       c6.execute("SELECT COUNT(*) FROM presenca WHERE anuncio_id NOT IN (SELECT id FROM anuncio)").fetchone()[0] == 0, "cascata sem orfaos em oferta/presenca")
    ok(c6.execute("SELECT COUNT(*) FROM evento WHERE vista_em IS NOT NULL").fetchone()[0] == 0, "eventos vistos antigos apagados")

    # ---------------------------------------------------------------------------- migracoes
    secao("7. Runner de migracoes (SQL numerado + schema_version)")
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        (td / "mig").mkdir()
        (td / "mig" / "0001_inicial.sql").write_text((MIG / "0001_inicial.sql").read_text(encoding="utf-8"), encoding="utf-8")
        db = str(td / "t.db")
        c = repo.abrir(db)
        ok(repo.migrar(c, td / "mig", T(1), db) == [1], "aplica 0001 em banco vazio")
        ok(repo.migrar(c, td / "mig", T(1), db) == [], "reexecutar e idempotente")
        catalogo(c)
        c.execute("INSERT INTO monitoramento (vertical_id,titulo,frequencia_min,parametros_json,criado_em,atualizado_em) VALUES (1,'x',60,'{}','2026-01-01T00:00:00Z','2026-01-01T00:00:00Z')")
        (td / "mig" / "0002_indice_extra.sql").write_text("CREATE INDEX idx_extra ON anuncio(titulo);\n", encoding="utf-8")
        ok(repo.migrar(c, td / "mig", T(2), db) == [2] and os.path.exists(db + ".pre-0002.bak"), "0002 aplicada; backup VACUUM INTO criado antes (banco ja tinha dados)")
        (td / "mig" / "0003_quebrada.sql").write_text("CREATE TABLE lixo (a INTEGER);\nINSERT INTO tabela_que_nao_existe VALUES (1);\n", encoding="utf-8")
        try:
            repo.migrar(c, td / "mig", T(3), db)
            ok(False, "0003 quebrada deveria falhar")
        except repo.MigracaoErro as e:
            ok(True, f"0003 quebrada falhou: {str(e)[:70]}")
        ok(c.execute("SELECT 1 FROM sqlite_master WHERE name='lixo'").fetchone() is None, "falha reverteu TUDO (a tabela 'lixo' criada antes do erro nao existe): DDL e atomico")
        ok(c.execute("SELECT MAX(versao) FROM schema_version").fetchone()[0] == 2 and not c.in_transaction, "schema_version continua em 2; conexao sem transacao aberta")
        (td / "mig" / "0003_quebrada.sql").unlink()
        (td / "mig" / "0001_inicial.sql").write_text((MIG / "0001_inicial.sql").read_text(encoding="utf-8") + "\n-- editada\n", encoding="utf-8")
        try:
            repo.migrar(c, td / "mig", T(4), db)
            ok(False, "migracao editada deveria ser detectada")
        except repo.MigracaoErro as e:
            ok("checksum" in str(e), "migracao ja aplicada e editada: detectada por checksum")
        (td / "mig" / "0001_inicial.sql").write_text((MIG / "0001_inicial.sql").read_text(encoding="utf-8"), encoding="utf-8")
        (td / "mig" / "0004_buraco.sql").write_text("SELECT 1;", encoding="utf-8")
        try:
            repo.migrar(c, td / "mig", T(5), db)
            ok(False, "buraco de numeracao deveria falhar")
        except repo.MigracaoErro as e:
            ok("buraco" in str(e), "buraco na numeracao (0003 ausente) e rejeitado")
        (td / "mig" / "0004_buraco.sql").unlink()
        (td / "mig" / "0002_indice_extra.sql").unlink()
        try:
            repo.migrar(c, td / "mig", T(6), db)
            ok(False, "banco mais novo que o codigo deveria falhar")
        except repo.MigracaoErro as e:
            ok("downgrade" in str(e), "banco mais novo que o codigo: recusa subir")
        c.close()

    # ---------------------------------------------------------------------------- concorrencia
    secao("8. WAL e concorrencia (leitor nao bloqueia, escritor espera o escritor)")
    with tempfile.TemporaryDirectory() as td:
        db = os.path.join(td, "w.db")
        w = novo_banco(db)
        mid = criar_mon(w)
        repo.registrar_verificacao(w, mid, A, T(1))
        w.close()
        res: dict = {}
        liberado = threading.Event()

        def escritor_lento():
            c = repo.abrir(db)
            c.execute("BEGIN IMMEDIATE")
            c.execute("UPDATE monitoramento SET titulo='mudou' WHERE id=?", (mid,))
            liberado.set()
            time.sleep(0.6)
            c.execute("COMMIT")
            c.close()

        th = threading.Thread(target=escritor_lento)
        th.start()
        liberado.wait()
        r = repo.abrir(db, somente_leitura=True)
        t0 = time.perf_counter()
        titulo = r.execute("SELECT titulo FROM monitoramento WHERE id=?", (mid,)).fetchone()[0]
        n = r.execute("SELECT COUNT(*) FROM presenca").fetchone()[0]
        dt_leitura = time.perf_counter() - t0
        ok(titulo == "Aluguel SP" and n == 50 and dt_leitura < 0.2, f"leitor le o snapshot anterior durante a escrita sem esperar ({dt_leitura*1000:.1f} ms)")
        try:
            r.execute("UPDATE monitoramento SET titulo='x'")
            ok(False, "conexao query_only deveria recusar escrita")
        except sqlite3.OperationalError:
            ok(True, "conexao de leitura (query_only) recusa escrita")
        w0 = sqlite3.connect(db, isolation_level=None, timeout=0)
        try:
            w0.execute("BEGIN IMMEDIATE")
            ok(False, "segundo escritor sem timeout deveria falhar")
        except sqlite3.OperationalError as e:
            ok("locked" in str(e), f"segundo escritor sem busy_timeout: '{e}'")
        w1 = repo.abrir(db)
        t0 = time.perf_counter()
        w1.execute("BEGIN IMMEDIATE")
        espera = time.perf_counter() - t0
        w1.execute("COMMIT")
        th.join()
        ok(0.2 < espera < 3.0, f"segundo escritor com busy_timeout=5000 espera ({espera:.2f} s) e entra apos o commit do primeiro")
        ok(r.execute("SELECT titulo FROM monitoramento WHERE id=?", (mid,)).fetchone()[0] == "mudou", "leitor ve o dado novo depois do commit")
        r.close(); w0.close(); w1.close()

    # ---------------------------------------------------------------------------- tamanho
    secao("9. Tamanho dos dados (simulacao)")
    base_tpl = A[0]
    with tempfile.TemporaryDirectory() as td:
        db = os.path.join(td, "s.db")
        s = novo_banco(db)
        mid = criar_mon(s)
        import random
        rnd = random.Random(7)
        N_ADS = 250
        nxt = [1]

        def mk(price=None):
            it = copy.deepcopy(base_tpl)
            it["id"] = str(7_000_000 + nxt[0]); nxt[0] += 1
            it["link"] = f"https://x/{it['id']}"
            it["preco_aluguel"] = price or float(rnd.randrange(1500, 9000))
            it["atributos"]["condominio"] = float(rnd.randrange(0, 1500))
            return it

        janela = [mk() for _ in range(N_ADS)]
        dias = sim_dias or 14
        verifs = dias * 24
        t0 = time.perf_counter()
        ts = lambda k: f"2027-{1 + (k // 24) // 28:02d}-{1 + (k // 24) % 28:02d}T{k % 24:02d}:00:00Z"
        for k in range(verifs):
            for j in range(N_ADS):
                if rnd.random() < 0.002:      # ~4,7% de renovacao por dia
                    janela[j] = mk()
                elif rnd.random() < 0.0005:   # ~1,2% de mudanca de preco por dia
                    janela[j]["preco_aluguel"] -= rnd.choice([100.0, 200.0, 500.0])
            repo.registrar_verificacao(s, mid, janela, ts(k))
        dt = time.perf_counter() - t0
        s.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        tam = os.path.getsize(db)
        cont = {t: s.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("verificacao", "anuncio", "oferta", "presenca", "evento")}
        print(f"  {dias} dias, {verifs} verificacoes x {N_ADS} anuncios, 1 monitoramento: {dt:.1f} s ({dt / verifs * 1000:.0f} ms por verificacao)")
        print(f"  linhas: {cont}; arquivo: {tam / 1024:.0f} KiB")
        try:
            por_tabela = {r[0]: r[1] for r in s.execute("SELECT name, SUM(pgsize) FROM dbstat GROUP BY name")}
            print("  bytes por tabela/indice (dbstat):", {k: v for k, v in sorted(por_tabela.items(), key=lambda kv: -kv[1])[:6]})
            of_bytes = sum(v for k, v in por_tabela.items() if k == "oferta" or k.startswith("idx_oferta") or k.startswith("ux_oferta"))
            b_row = of_bytes / cont["oferta"]
            print(f"  oferta (tabela + indices): {b_row:.0f} bytes/linha; sem deduplicacao teria {verifs * N_ADS} linhas = {verifs * N_ADS * b_row / 1024 / 1024:.1f} MiB so em {dias} dias")
        except sqlite3.OperationalError:
            print("  (dbstat indisponivel nesta build)")
        ok(cont["oferta"] < verifs * N_ADS / 100, f"oferta cresce com mudancas ({cont['oferta']} linhas), nao com verificacoes ({verifs * N_ADS} seriam gravadas sem dedup)")
        por_ver = tam / verifs
        print(f"  extrapolacao linear (1 monitoramento, 250 anuncios na janela, a cada 1 h, ~4,7%/dia de renovacao): ~{tam / dias * 365 / 1024 / 1024:.1f} MiB/ano; "
              f"{por_ver:.0f} bytes por verificacao em media (inclui o crescimento de anuncio/oferta por renovacao)")
        s.close()

    print(f"\nRESUMO: {TOTAL - len(FALHAS)}/{TOTAL} verificacoes passaram")
    if FALHAS:
        print("FALHAS:")
        for f in FALHAS:
            print(" -", f)
        sys.exit(1)


if __name__ == "__main__":
    d = int(sys.argv[sys.argv.index("--sim") + 1]) if "--sim" in sys.argv else 0
    main(d)
