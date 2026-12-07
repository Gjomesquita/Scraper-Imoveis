"""Testes do extrator rsc_json com HTML sintético mínimo."""

import json
from typing import Any

import pytest
from scraper_engine.errors import ExtractionError
from scraper_engine.extract import extract_rsc_json


def html_rsc(*payloads: Any) -> str:
    """Monta HTML com um ``self.__next_f.push([1,"..."])`` por payload (JSON escapado)."""
    scripts = [
        f"<script>self.__next_f.push([1,{json.dumps(json.dumps(p, ensure_ascii=False))}])</script>"
        for p in payloads
    ]
    return "<html><body>" + "".join(scripts) + "</body></html>"


def test_extrai_itens_e_decodifica_escapes() -> None:
    html = html_rsc({"ads": [{"id": 1, "t": 'Casa "boa" [novo] ção'}, {"id": 2, "t": "b"}]})
    r = extract_rsc_json(html, "ads", ["id"])
    assert r.itens_brutos == 2
    assert r.itens[0]["t"] == 'Casa "boa" [novo] ção'
    assert r.descartados == {}


def test_payload_dividido_em_varios_pushes() -> None:
    texto = json.dumps({"ads": [{"id": 1}, {"id": 2}]})
    meio = len(texto) // 2
    html = (
        f"<script>self.__next_f.push([1,{json.dumps(texto[:meio])}])</script>"
        f"<script>self.__next_f.push([1,{json.dumps(texto[meio:])}])</script>"
    )
    assert [i["id"] for i in extract_rsc_json(html, "ads").itens] == [1, 2]


def test_escolhe_o_maior_array() -> None:
    html = html_rsc({"a": {"ads": [{"id": 9}]}}, {"ads": [{"id": 1}, {"id": 2}]})
    assert extract_rsc_json(html, "ads").itens_brutos == 2


def test_descarta_sem_require_e_conta() -> None:
    html = html_rsc(
        {"ads": [{"id": 1}, {"adv": "x"}, {"adv": "y"}, {"id": ""}, "texto", {"id": 3}]}
    )
    r = extract_rsc_json(html, "ads", ["id"])
    assert [i["id"] for i in r.itens] == [1, 3]
    assert r.itens_brutos == 6
    assert r.descartados == {"sem:id": 3, "item_nao_objeto": 1}


def test_require_aceita_caminho_pontilhado() -> None:
    html = html_rsc({"ads": [{"a": {"b": 1}}, {"a": {}}]})
    r = extract_rsc_json(html, "ads", ["a.b"])
    assert len(r.itens) == 1
    assert r.descartados == {"sem:a.b": 1}


def test_sem_marcador_levanta_erro() -> None:
    with pytest.raises(ExtractionError, match="marcador"):
        extract_rsc_json("<html><body>nada</body></html>", "ads")


def test_sem_array_levanta_erro() -> None:
    with pytest.raises(ExtractionError, match="'ads'"):
        extract_rsc_json(html_rsc({"outra": [1]}), "ads")


def test_array_vazio_e_pagina_legitimamente_sem_itens() -> None:
    r = extract_rsc_json(html_rsc({"ads": []}), "ads")
    assert r.itens == []
    assert r.itens_brutos == 0


def test_total_e_page_size_opcionais() -> None:
    html = html_rsc({"totalOfAds": 321, "pageSize": 50, "ads": [{"id": 1}]})
    r = extract_rsc_json(html, "ads", [], "totalOfAds", "pageSize")
    assert (r.total, r.page_size) == (321, 50)
    r2 = extract_rsc_json(html, "ads")
    assert (r2.total, r2.page_size) == (None, None)
    r3 = extract_rsc_json(html, "ads", [], "naoExiste", "tambemNao")
    assert (r3.total, r3.page_size) == (None, None)
