"""Valida a saída da PoC-2: unicidade, preenchimento e coerência do total com o título."""
import json
import re
import sys
from collections import Counter
from pathlib import Path


def money(s):
    s = re.sub(r"[^\d,.]", "", s)
    return float(s.replace(".", "").replace(",", ".")) if "," in s else float(s.replace(".", ""))


for f in sys.argv[1:]:
    items = [json.loads(l) for l in Path(f).read_text(encoding="utf-8").splitlines() if l.strip()]
    n = len(items)
    ids = [i["id"] for i in items]
    pct = lambda k: round(100 * sum(1 for i in items if i.get(k) is not None) / n)
    apct = lambda k: round(100 * sum(1 for i in items if i["atributos"].get(k) is not None) / n)
    ok = bad = sem_titulo = 0
    for i in items:
        m = re.search(r"R\$\s*([\d.,]+)\s*/m", i["titulo"] or "")
        if not m or i.get("total_mensal") is None:
            sem_titulo += 1
            continue
        if abs(money(m.group(1)) - i["total_mensal"]) <= 1:
            ok += 1
        else:
            bad += 1
    print(Path(f).name, f"| itens={n} ids_unicos={len(set(ids))}")
    print("  preenchido %:", {k: pct(k) for k in ["link", "titulo", "preco_venda", "preco_aluguel", "imagem", "cidade", "bairro", "uf", "anunciado_em", "total_mensal"]})
    print("  atributos %:", {k: apct(k) for k in ["area_m2", "quartos", "banheiros", "vagas", "condominio", "iptu", "tipo_imovel"]})
    print(f"  total == titulo: ok={ok} divergente={bad} sem_valor_no_titulo={sem_titulo}")
    print("  tipos:", Counter(i["atributos"].get("tipo_imovel") for i in items).most_common(5))
