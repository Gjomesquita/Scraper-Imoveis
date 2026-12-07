"""PoC-2: extrai e normaliza anúncios das fixtures salvas na PoC-1 (sem rede).

Uso: python poc2.py <spec.yaml> <pagina.html> [saida.jsonl]
Protótipo mínimo: spec YAML validada por Pydantic, extrator rsc_json,
normalizadores nomeados, atributos mapeados por dados, saída JSONL.
"""
import json
import re
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import yaml
from pydantic import BaseModel, Field


# ---------------- spec (Pydantic) ----------------
class FieldSpec(BaseModel):
    path: str
    parse: List[str] = Field(default_factory=list)


class AttrMap(BaseModel):
    field: str
    parse: List[str] = Field(default_factory=list)
    # enum: valor do enum fechado da vertical -> trechos (minusculos) que o texto da fonte pode conter.
    # Primeiro que casar vence; sem casar, vale enum_default. O texto original vai para raw_field.
    enum: Optional[Dict[str, List[str]]] = None
    enum_default: Optional[str] = None
    raw_field: Optional[str] = None


class AttributesSpec(BaseModel):
    from_: str = Field(alias="from")
    name_key: str
    value_key: str
    map: Dict[str, AttrMap]


class ExtractSpec(BaseModel):
    type: str
    items_key: str
    require: List[str] = Field(default_factory=list)


class SourceSpec(BaseModel):
    source: str
    name: Optional[str] = None
    base_url: Optional[str] = None
    vertical: str
    robots_policy: str = "strict"
    last_verified: Optional[date] = None  # YAML lê 2026-12-03 como data, não texto
    extract: ExtractSpec
    fields: Dict[str, FieldSpec]
    attributes: AttributesSpec


# ---------------- normalizadores ----------------
def money_br(v: Any) -> Optional[float]:
    """'R$ 4.886' -> 4886.0 ; 'R$ 1.234,56' -> 1234.56 ; mantém centavos."""
    if v is None:
        return None
    s = re.sub(r"[^\d,.]", "", str(v))
    if not s:
        return None
    if "," in s:
        s = s.replace(".", "").replace(",", ".")
    else:
        s = s.replace(".", "")
    try:
        return float(s)
    except ValueError:
        return None


def area_m2(v: Any) -> Optional[float]:
    m = re.search(r"\d+(?:[.,]\d+)?", str(v or ""))
    return float(m.group().replace(",", ".")) if m else None


def int_first(v: Any) -> Optional[int]:
    m = re.search(r"\d+", str(v or ""))
    return int(m.group()) if m else None


def epoch_to_iso(v: Any) -> Optional[str]:
    try:
        return datetime.fromtimestamp(int(v), tz=timezone.utc).isoformat()
    except (TypeError, ValueError, OSError):
        return None


NORMALIZERS: Dict[str, Callable[[Any], Any]] = {
    "money_br": money_br,
    "area_m2": area_m2,
    "int_first": int_first,
    "epoch_to_iso": epoch_to_iso,
    "str": lambda v: None if v is None else str(v),
}


def enum_map(value: Any, enum: Dict[str, List[str]], default: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    texto = str(value).lower()
    for chave, trechos in enum.items():
        if any(t in texto for t in trechos):
            return chave
    return default


def apply(value: Any, chain: List[str]) -> Any:
    for name in chain:
        value = NORMALIZERS[name](value)
    return value


# ---------------- extrator rsc_json ----------------
def rsc_text(html: str) -> str:
    parts = []
    for m in re.finditer(r'self\.__next_f\.push\(\[1,"(.*?)"\]\)</script>', html, re.S):
        try:
            parts.append(json.loads('"' + m.group(1) + '"'))
        except json.JSONDecodeError:
            pass
    return "".join(parts)


def items_array(text: str, key: str) -> List[dict]:
    """Maior array JSON '"<key>":[...]' do payload (balanceando colchetes)."""
    best: List[dict] = []
    for m in re.finditer(r'"%s":\[' % re.escape(key), text):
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
                        arr = json.loads(text[i : j + 1])
                        if isinstance(arr, list) and len(arr) > len(best):
                            best = arr
                    except json.JSONDecodeError:
                        pass
                    break
    return best


def get_path(obj: Any, path: str) -> Any:
    for part in path.split("."):
        if obj is None:
            return None
        if isinstance(obj, list):
            try:
                obj = obj[int(part)]
            except (ValueError, IndexError):
                return None
        elif isinstance(obj, dict):
            obj = obj.get(part)
        else:
            return None
    return obj


# ---------------- pipeline ----------------
def extract(spec: SourceSpec, html: str) -> Dict[str, Any]:
    raw = items_array(rsc_text(html), spec.extract.items_key)
    stats = {"itens_brutos": len(raw), "descartados_sem_campo_obrigatorio": 0, "erros_normalizacao": 0}
    items: List[dict] = []
    for r in raw:
        if not isinstance(r, dict) or any(not r.get(k) for k in spec.extract.require):
            stats["descartados_sem_campo_obrigatorio"] += 1
            continue
        item: Dict[str, Any] = {"fonte": spec.source, "vertical": spec.vertical}
        for name, f in spec.fields.items():
            try:
                item[name] = apply(get_path(r, f.path), f.parse)
            except Exception:
                item[name] = None
                stats["erros_normalizacao"] += 1
        attrs: Dict[str, Any] = {}
        for p in get_path(r, spec.attributes.from_) or []:
            m = spec.attributes.map.get(p.get(spec.attributes.name_key))
            if m:
                bruto = apply(p.get(spec.attributes.value_key), m.parse)
                if m.enum:
                    attrs[m.field] = enum_map(bruto, m.enum, m.enum_default)
                    if m.raw_field:
                        attrs[m.raw_field] = bruto
                    if attrs[m.field] == m.enum_default:
                        stats[m.field + "_default"] = stats.get(m.field + "_default", 0) + 1
                else:
                    attrs[m.field] = bruto
        item["atributos"] = attrs
        # D32: finalidade vem de listingCategoryId (1001 = venda, 1002 = aluguel). Anuncio de venda
        # e aluguel ao mesmo tempo sao dois anuncios na OLX; nao existe finalidade "ambas".
        # Categoria desconhecida: os dois valores ficam nulos (contado no relatorio).
        finalidade = {"1001": "venda", "1002": "aluguel"}.get(str(item.get("categoria_id")))
        preco = item.pop("preco", None)
        item["finalidade"] = finalidade
        item["preco_venda"] = preco if finalidade == "venda" else None
        item["preco_aluguel"] = preco if finalidade == "aluguel" else None
        if finalidade is None:
            stats["sem_finalidade"] = stats.get("sem_finalidade", 0) + 1
        # regra da vertical imoveis (D19): total mensal so para aluguel
        if item["preco_aluguel"] is not None:
            item["total_mensal"] = round(
                item["preco_aluguel"] + (attrs.get("condominio") or 0) + (attrs.get("iptu") or 0), 2
            )
        items.append(item)
    stats["itens"] = len(items)
    return {"items": items, "stats": stats}


def main() -> None:
    spec = SourceSpec.model_validate(yaml.safe_load(Path(sys.argv[1]).read_text(encoding="utf-8")))
    html = Path(sys.argv[2]).read_text(encoding="utf-8")
    res = extract(spec, html)
    out = Path(sys.argv[3]) if len(sys.argv) > 3 else None
    if out:
        out.write_text("\n".join(json.dumps(i, ensure_ascii=False) for i in res["items"]) + "\n", encoding="utf-8")
    print(json.dumps(res["stats"], ensure_ascii=False))


if __name__ == "__main__":
    main()
