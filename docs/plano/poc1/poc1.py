import json
import random
import re
import time
from pathlib import Path

from curl_cffi import requests

OUT = Path(__file__).parent / "fixtures"
OUT.mkdir(exist_ok=True)

BASE = "https://www.olx.com.br/imoveis/aluguel/estado-sp/sao-paulo-e-regiao"
CASES = [
    ("A_path_chrome", BASE, "chrome"),
    ("B_path_chrome110", BASE, "chrome110"),
    ("C_query_precos", BASE + "?ps=1500&pe=4000", "chrome110"),
    ("D_query_pagina2", BASE + "?o=2", "chrome110"),
]

report = []
for i, (name, url, imp) in enumerate(CASES):
    if i:
        time.sleep(random.uniform(7, 11))
    try:
        r = requests.get(url, impersonate=imp, timeout=30)
        html = r.text
        (OUT / f"{name}.html").write_text(html, encoding="utf-8")
        info = {
            "case": name,
            "url": url,
            "impersonate": imp,
            "status": r.status_code,
            "bytes": len(html),
            "cloudflare_block": bool(re.search(r"you have been blocked|cf-error|Attention Required", html, re.I)),
            "has_next_data": "__NEXT_DATA__" in html,
            "has_next_f": "self.__next_f" in html,
            "olx_adcard": len(re.findall(r"olx-adcard", html)),
            "title": (re.search(r"<title>(.*?)</title>", html, re.S | re.I) or [None, None])[1],
        }
    except Exception as e:
        info = {"case": name, "url": url, "impersonate": imp, "error": repr(e)}
    report.append(info)
    print(json.dumps(info, ensure_ascii=False), flush=True)

(OUT / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
