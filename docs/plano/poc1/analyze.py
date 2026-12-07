import json
import re
import sys
from pathlib import Path

FIX = Path(__file__).parent / "fixtures"


def chunks(html):
    out = []
    for m in re.finditer(r'self\.__next_f\.push\(\[1,"(.*?)"\]\)</script>', html, re.S):
        try:
            out.append(json.loads('"' + m.group(1) + '"'))
        except Exception:
            pass
    return "".join(out)


def find_ads(text):
    # procura o array "ads":[ ... ] balanceando colchetes
    res = []
    for m in re.finditer(r'"ads":\[', text):
        i = m.end() - 1
        depth = 0
        for j in range(i, len(text)):
            c = text[j]
            if c == "[":
                depth += 1
            elif c == "]":
                depth -= 1
                if depth == 0:
                    try:
                        res.append(json.loads(text[i : j + 1]))
                    except Exception as e:
                        res.append(("erro", str(e)[:80]))
                    break
    return res


for name in ["A_path_chrome", "C_query_precos", "D_query_pagina2"]:
    html = (FIX / f"{name}.html").read_text(encoding="utf-8")
    txt = chunks(html)
    arrays = find_ads(txt)
    print("==", name, "| texto RSC:", len(txt), "| arrays ads:", [len(a) if isinstance(a, list) else a for a in arrays])
    best = max((a for a in arrays if isinstance(a, list)), key=len, default=[])
    if not best:
        continue
    if name == "A_path_chrome":
        ad = next((a for a in best if isinstance(a, dict) and a.get("price")), best[0])
        print("chaves do anuncio:", sorted(ad.keys()))
        print(json.dumps(ad, ensure_ascii=False)[:1800])
        (FIX / "amostra_anuncio.json").write_text(json.dumps(ad, ensure_ascii=False, indent=2), encoding="utf-8")
    prices = []
    for a in best:
        if isinstance(a, dict):
            p = a.get("price") or a.get("priceValue")
            prices.append(p)
    print("n anuncios:", len(best), "| amostra precos:", prices[:12])
    ids = [a.get("listId") for a in best if isinstance(a, dict)]
    (FIX / f"ids_{name}.json").write_text(json.dumps(ids), encoding="utf-8")

a = set(json.loads((FIX / "ids_A_path_chrome.json").read_text()))
c = set(json.loads((FIX / "ids_C_query_precos.json").read_text()))
d = set(json.loads((FIX / "ids_D_query_pagina2.json").read_text()))
print("interseccao A e C:", len(a & c), "| A e pagina 2 (D):", len(a & d), "| tamanhos:", len(a), len(c), len(d))
