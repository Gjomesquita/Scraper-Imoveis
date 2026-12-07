"""PoC-3: compra e outros tipos de imóvel na OLX (5 requisições espaçadas)."""
import json, random, re, time
from pathlib import Path
from curl_cffi import requests

OUT = Path(__file__).parent / "fixtures"
R = "https://www.olx.com.br/imoveis"
CASES = [
    ("venda_geral", f"{R}/venda/estado-sp/sao-paulo-e-regiao"),
    ("venda_apartamentos", f"{R}/venda/apartamentos/estado-sp/sao-paulo-e-regiao"),
    ("venda_casas", f"{R}/venda/casas/estado-sp/sao-paulo-e-regiao"),
    ("venda_terrenos", f"{R}/venda/terrenos/estado-sp/sao-paulo-e-regiao"),
    ("aluguel_apartamentos", f"{R}/aluguel/apartamentos/estado-sp/sao-paulo-e-regiao"),
]
report = []
for i, (name, url) in enumerate(CASES):
    if i:
        time.sleep(random.uniform(7, 11))
    try:
        r = requests.get(url, impersonate="chrome110", timeout=30)
        html = r.text
        (OUT / f"{name}.html").write_text(html, encoding="utf-8")
        info = {"case": name, "url": url, "status": r.status_code, "bytes": len(html),
                "cloudflare_block": bool(re.search(r"you have been blocked|Attention Required", html, re.I)),
                "has_next_f": "self.__next_f" in html,
                "final_url": str(r.url)}
    except Exception as e:
        info = {"case": name, "url": url, "error": repr(e)}
    report.append(info)
    print(json.dumps(info, ensure_ascii=False), flush=True)
(OUT / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
