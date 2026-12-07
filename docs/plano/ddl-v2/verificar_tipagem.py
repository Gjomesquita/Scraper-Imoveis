"""D37: confere as restricoes de tipagem do DDL (formato de data, FKs, enums, CHECKs do catalogo e da saude)."""
import re
import sqlite3
import sys
from enum import Enum
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
import repo  # noqa: E402
import verificar as V  # noqa: E402  (reaproveita novo_banco/catalogo)

N = [0, 0]


def ok(c, m):
    N[0] += 1
    N[1] += bool(c)
    print(("  [OK]   " if c else "  [FALHA] ") + m)


def rejeita(conn, sql, msg, *p):
    try:
        conn.execute(sql, p)
        ok(False, msg + " (deveria falhar)")
        conn.execute("ROLLBACK") if conn.in_transaction else None
    except sqlite3.IntegrityError:
        ok(True, msg)


class Kind(str, Enum):          # copia do enum do S2 (no codigo real e o proprio enum que o teste le)
    OK = "ok"; NETWORK = "network"; RATE_LIMITED = "rate_limited"; BLOCKED = "blocked"; SERVER_ERROR = "server_error"
    CLIENT_ERROR = "client_error"; UNEXPECTED_REDIRECT = "unexpected_redirect"; PAYLOAD_MISSING = "payload_missing"
    LAYOUT_BROKEN = "layout_broken"


class Estado(str, Enum):
    FECHADO = "fechado"; ABERTO = "aberto"; MEIO_ABERTO = "meio_aberto"


class Finalidade(str, Enum):
    VENDA = "venda"; ALUGUEL = "aluguel"


T = "2026-12-04T00:00:00Z"
c = V.novo_banco()
print("== D37: tipagem ==")
# ---- datas
mon = "INSERT INTO monitoramento (vertical_id,titulo,frequencia_min,parametros_json,criado_em,atualizado_em) VALUES (1,'x',60,'{}',?,?)"
rejeita(c, mon, "data com offset (+00:00) e rejeitada: so UTC com Z", "2026-12-04T00:00:00+00:00", T)
rejeita(c, mon, "data sem hora e rejeitada", "2026-12-04", T)
rejeita(c, mon, "data impossivel (31 de fevereiro) e rejeitada", "2026-02-31T00:00:00Z", T)
rejeita(c, mon, "texto qualquer ('a') e rejeitado como data", "a", T)
c.execute(mon, (T, T))
ok(True, "data valida em UTC com Z e aceita")
# ---- frequencia, UF
rejeita(c, "INSERT INTO monitoramento (vertical_id,titulo,frequencia_min,parametros_json,criado_em,atualizado_em) VALUES (1,'x',1,'{}',?,?)", "frequencia abaixo de 5 min e rejeitada", T, T)
rejeita(c, "INSERT INTO monitoramento (vertical_id,titulo,frequencia_min,parametros_json,criado_em,atualizado_em) VALUES (1,'x',1440,'{}',?,?)", "diario (1440) exige hora_diario", T, T)
rejeita(c, "UPDATE monitoramento SET referencia_uf='sp'", "UF minuscula e rejeitada (so duas maiusculas)")
# ---- FKs do catalogo
rejeita(c, "INSERT INTO monitoramento (vertical_id,titulo,frequencia_min,parametros_json,criado_em,atualizado_em) VALUES (99,'x',60,'{}',?,?)", "monitoramento de vertical inexistente e rejeitado", T, T)
rejeita(c, "INSERT INTO anuncio (fonte_id,codigo_na_fonte,link,titulo,primeira_vez,ultimo_visto) VALUES (99,'1','l','t',?,?)", "anuncio de fonte inexistente e rejeitado", T, T)
try:
    repo.registrar_verificacao(c, 1, [dict(fonte="nao-cadastrada", id="1", link="l", titulo="t")], T)
    ok(False, "fonte fora do catalogo deveria falhar")
except LookupError:
    ok(True, "registrar_verificacao com fonte fora do catalogo falha, sem anuncio solto")
    if c.in_transaction:
        c.execute("ROLLBACK")
rejeita(c, "INSERT INTO fonte (slug,vertical_id,dominio_id,nome,url_base,spec_arquivo,spec_hash,criado_em,atualizado_em) VALUES ('Ruim Slug',1,1,'n','https://x',?,?,?,?)", "slug com maiuscula/espaco e rejeitado", "f.yaml", "a" * 64, T, T)
rejeita(c, "INSERT INTO fonte (slug,vertical_id,dominio_id,nome,url_base,spec_arquivo,spec_hash,criado_em,atualizado_em) VALUES ('ok',1,1,'n','ftp://x',?,?,?,?)", "url_base que nao e http(s) e rejeitada", "f.yaml", "a" * 64, T, T)
rejeita(c, "INSERT INTO fonte (slug,vertical_id,dominio_id,nome,url_base,spec_arquivo,spec_hash,robots_policy,criado_em,atualizado_em) VALUES ('ok',1,1,'n','https://x',?,?,'talvez',?,?)", "robots_policy fora de strict/ignore e rejeitada", "f.yaml", "a" * 64, T, T)
rejeita(c, "INSERT INTO fonte (slug,vertical_id,dominio_id,nome,url_base,spec_arquivo,spec_hash,criado_em,atualizado_em) VALUES ('ok',1,1,'n','https://x',?,?,?,?)", "spec_hash que nao e sha256 (64 hex) e rejeitado", "f.yaml", "abc", T, T)
rejeita(c, "INSERT INTO dominio (host,atualizado_em) VALUES ('WWW.Olx.com.br',?)", "host com maiuscula e rejeitado", T)
rejeita(c, "INSERT INTO monitoramento_fonte (monitoramento_id,fonte_id) VALUES (1,99)", "monitoramento_fonte com fonte inexistente e rejeitada")
c.execute("INSERT INTO monitoramento_fonte (monitoramento_id,fonte_id) VALUES (1,1)")
rejeita(c, "INSERT INTO monitoramento_fonte (monitoramento_id,fonte_id) VALUES (1,1)", "mesma fonte duas vezes no monitoramento e rejeitada")
# ---- sincronizar catalogo e idempotente; spec nova atualiza
n0 = c.execute("SELECT COUNT(*) FROM fonte").fetchone()[0]
V.catalogo(c)
ok(c.execute("SELECT COUNT(*) FROM fonte").fetchone()[0] == n0 and c.execute("SELECT COUNT(*) FROM dominio").fetchone()[0] == 2, "sincronizar o catalogo duas vezes nao duplica vertical, dominio nem fonte")
repo.sincronizar_catalogo(c, "2026-12-05T00:00:00Z", dict(slug="imoveis", nome="Imoveis", schema_versao=2, schema_hash="b" * 64), "www.olx.com.br",
                          dict(slug="olx-imoveis", nome="olx", url_base="https://www.olx.com.br/imoveis", spec_arquivo="f.yaml", spec_hash="c" * 64))
r = c.execute("SELECT f.spec_hash, f.atualizado_em, v.schema_versao FROM fonte f JOIN vertical v ON v.id=f.vertical_id WHERE f.slug='olx-imoveis'").fetchone()
ok(r[0] == "c" * 64 and r[1] == "2026-12-05T00:00:00Z" and r[2] == 2, "spec/schema com hash novo atualiza a linha e a data (mudanca rastreavel)")
# ---- saude
rejeita(c, "INSERT INTO fonte_saude (fonte_id,estado,atualizado_em) VALUES (1,'aberto',?)", "estado 'aberto' sem aberto_ate e rejeitado", T)
rejeita(c, "INSERT INTO fonte_saude (fonte_id,estado,atualizado_em) VALUES (1,'quebrado',?)", "estado fora do enum e rejeitado", T)
rejeita(c, "INSERT INTO fonte_saude (fonte_id,falhas_json,atualizado_em) VALUES (1,'[1]',?)", "falhas_json precisa ser objeto", T)
c.execute("INSERT INTO fonte_saude (fonte_id,estado,aberto_ate,ultimo_tipo,atualizado_em) VALUES (1,'aberto',?, 'blocked', ?)", ("2026-12-04T01:00:00Z", T))
rejeita(c, "INSERT INTO requisicao_log (em,fonte_id,tipo,tentativa) VALUES (?,1,'desconhecido',1)", "tipo de falha fora da taxonomia do S2 e rejeitado", T)
rejeita(c, "INSERT INTO requisicao_log (em,fonte_id,status_http,tipo,tentativa) VALUES (?,1,99,'ok',1)", "status HTTP fora de 100..599 e rejeitado", T)
c.execute("INSERT INTO requisicao_log (em,fonte_id,status_http,tipo,tentativa) VALUES (?,1,403,'blocked',1)", (T,))
c.execute("DELETE FROM fonte WHERE id=1") if False else None
# ---- tipo_imovel
ok(c.execute("SELECT COUNT(*) FROM tipo_imovel").fetchone()[0] == 5, "lookup tipo_imovel semeado: apartamento, casa, terreno, comercial, outro")
ok({k: v for k, v in repo.TIPO_IMOVEL_ID.items()} == {r["slug"]: r["id"] for r in c.execute("SELECT id, slug FROM tipo_imovel")}, "ids de TIPO_IMOVEL_ID no codigo == ids do lookup no banco")
rejeita(c, "INSERT INTO anuncio (fonte_id,codigo_na_fonte,link,titulo,primeira_vez,ultimo_visto) VALUES (1,'7','l','t',?,?)", "(dummy) so para preparar a oferta -- deve passar", T, T) if False else None
c.execute("INSERT INTO anuncio (fonte_id,codigo_na_fonte,link,titulo,primeira_vez,ultimo_visto) VALUES (1,'7','l','t',?,?)", (T, T))
rejeita(c, "INSERT INTO oferta (anuncio_id,vigente_desde,visto_ate,chave_estado,tipo_imovel_id) VALUES (1,?,?,'k',99)", "tipo_imovel_id inexistente e rejeitado", T, T)
# ---- D38: hora do dia em minutos, formatos do catalogo e I10 (monitoramento so usa fontes da propria vertical)
H = "d" * 64
mon_d = "INSERT INTO monitoramento (vertical_id,titulo,frequencia_min,hora_diario_min,parametros_json,criado_em,atualizado_em) VALUES (1,'d',1440,?,'{}',?,?)"
rejeita(c, mon_d, "hora_diario_min 1440 (24:00) e rejeitada", 1440, T, T)
rejeita(c, mon_d, "hora_diario_min negativa e rejeitada", -1, T, T)
rejeita(c, mon_d, "hora_diario_min como texto ('29:59') e rejeitada pelo STRICT", "29:59", T, T)
c.execute(mon_d, (1439, T, T))
ok(True, "hora_diario_min 1439 (23:59) e aceita")
fonte_sql = "INSERT INTO fonte (slug,vertical_id,dominio_id,nome,url_base,spec_arquivo,spec_hash,criado_em,atualizado_em) VALUES (?,1,1,'n',?,?,?,?,?)"
rejeita(c, fonte_sql, "url_base 'httpx://a' e rejeitada", "u1", "httpx://a", "f.yaml", H, T, T)
rejeita(c, fonte_sql, "url_base sem host ('https://') e rejeitada", "u2", "https://", "f.yaml", H, T, T)
rejeita(c, fonte_sql, "spec_hash com 64 caracteres nao hexadecimais e rejeitado", "u3", "https://x", "f.yaml", "z" * 64, T, T)
rejeita(c, fonte_sql, "spec_hash com hexadecimal maiusculo e rejeitado", "u4", "https://x", "f.yaml", "D" * 64, T, T)
rejeita(c, fonte_sql, "spec_arquivo com caminho absoluto (/...) e rejeitado", "u5", "https://x", "/home/x/f.yaml", H, T, T)
rejeita(c, fonte_sql, "spec_arquivo com caminho de unidade (C:...) e rejeitado", "u6", "https://x", "C:/x/f.yaml", H, T, T)
rejeita(c, "INSERT INTO dominio (host,atualizado_em) VALUES ('a..b',?)", "host com '..' e rejeitado", T)
rejeita(c, "INSERT INTO dominio (host,atualizado_em) VALUES ('.a.com',?)", "host que comeca com '.' e rejeitado", T)
rejeita(c, "INSERT INTO dominio (host,atualizado_em) VALUES ('a.com.',?)", "host que termina com '.' e rejeitado", T)
rejeita(c, "INSERT INTO verificacao (monitoramento_id,status,iniciada_em,paginas) VALUES (1,'ok',?,-1)", "contador negativo em verificacao e rejeitado", T)
c.execute("INSERT INTO vertical (slug,nome,schema_versao,schema_hash,criado_em,atualizado_em) VALUES ('veiculos','Veiculos',1,?,?,?)", (H, T, T))
c.execute("INSERT INTO fonte (slug,vertical_id,dominio_id,nome,url_base,spec_arquivo,spec_hash,criado_em,atualizado_em) VALUES ('fonte-veiculos',2,1,'v','https://v',?,?,?,?)", ("v.yaml", H, T, T))
vid = c.execute("SELECT id FROM fonte WHERE slug='fonte-veiculos'").fetchone()[0]
rejeita(c, "INSERT INTO monitoramento_fonte (monitoramento_id,fonte_id) VALUES (1,?)", "I10: monitoramento de imoveis com fonte de outra vertical e rejeitado", vid)
rejeita(c, "UPDATE monitoramento_fonte SET fonte_id=? WHERE monitoramento_id=1", "I10: trocar a fonte por uma de outra vertical e rejeitado", vid)
rejeita(c, "UPDATE fonte SET vertical_id=2 WHERE id=1", "I10: mudar a vertical de uma fonte ja ligada a monitoramento e rejeitado")
rejeita(c, "UPDATE monitoramento SET vertical_id=2 WHERE id=1", "I10: mudar a vertical de um monitoramento com fontes e rejeitado")
c.execute("INSERT INTO monitoramento (vertical_id,titulo,frequencia_min,parametros_json,criado_em,atualizado_em) VALUES (2,'v',60,'{}',?,?)", (T, T))
mid = c.execute("SELECT id FROM monitoramento WHERE titulo='v'").fetchone()[0]
c.execute("INSERT INTO monitoramento_fonte (monitoramento_id,fonte_id) VALUES (?,?)", (mid, vid))
ok(True, "I10: monitoramento de veiculos com fonte de veiculos e aceito")
# ---- paridade enum Python x CHECK do banco (impede divergir em silencio)
sql = (HERE / "migrations" / "0001_inicial.sql").read_text(encoding="utf-8")


def conjunto(tabela_coluna):
    m = re.search(tabela_coluna + r".*?IN\s*\(([^)]*)\)", sql, re.S)
    return set(re.findall(r"'([^']+)'", m.group(1)))


ok(conjunto(r"ultimo_tipo\s+TEXT CHECK \(ultimo_tipo IS NULL OR ultimo_tipo") == {k.value for k in Kind}, "CHECK de fonte_saude.ultimo_tipo == enum Kind do S2")
ok(conjunto(r"CREATE TABLE requisicao_log.*?tipo\s+TEXT NOT NULL CHECK \(tipo") == {k.value for k in Kind}, "CHECK de requisicao_log.tipo == enum Kind do S2")
ok(conjunto(r"estado\s+TEXT NOT NULL DEFAULT 'fechado' CHECK \(estado") == {k.value for k in Estado}, "CHECK de fonte_saude.estado == enum Estado")
ok(conjunto(r"finalidade\s+TEXT CHECK \(finalidade") == {k.value for k in Finalidade}, "CHECK de oferta.finalidade == enum Finalidade (D32)")
print(f"\nRESUMO: {N[1]}/{N[0]} verificacoes de tipagem passaram")
sys.exit(0 if N[0] == N[1] else 1)
