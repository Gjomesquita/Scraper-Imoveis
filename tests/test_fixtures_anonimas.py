"""Contrato das fixtures anonimizadas (D41): roda no CI e nunca precisa do HTML bruto.

Para TODA fixture em ``verticals/imoveis/tests/fixtures/olx`` falha se:

1. sobrar chave de item fora da lista de permissão;
2. aparecer telefone, e-mail, CPF/CNPJ ou URL fora de ``fixture.invalid``;
3. houver ``listId`` fora da faixa de fixture (>= 9000000001);
4. o arquivo passar de 120 KB;
5. faltar o ``.meta.json``.

Há também testes do próprio detector (injetam uma violação em ``tmp_path`` e exigem falha),
do determinismo do redutor e de que as fixtures dos lotes ao vivo de 2026-12-10 (D93) e de
2026-12-12 (D121) continuam mostrando o caso que o ``.meta.json`` diz.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest
from reduzir_fixture import (
    CAMPOS_EXPANSAO,
    CAMPOS_IMAGEM,
    CAMPOS_ITEM,
    CAMPOS_LOCALIZACAO,
    CAMPOS_PROPRIEDADE,
    CAMPOS_SLOT,
    CAMPOS_TOPO,
    ID_FIXTURE_INICIAL,
    MARCADOR_CONSTRUTORA,
    PROPRIEDADE_CONSTRUTORA,
    PROPRIEDADES_PERMITIDAS,
    detectar_pii,
    limpar_texto,
    montar_html,
    percorrer_strings,
    reduzir_html,
    reescrever_canonica,
    rsc_objetos,
)

RAIZ = Path(__file__).resolve().parent.parent
PASTA_FIXTURES = RAIZ / "verticals" / "imoveis" / "tests" / "fixtures" / "olx"
LIMITE_BYTES = 120 * 1024

#: Caminhos (último trecho) cujo valor é uma URL: só se confere o domínio, não telefone.
CAMPOS_URL = ("url", "original", "originalWebp", "canonicalUrl")

#: Fixtures do lote ao vivo de 2026-12-10 (D93).
CASOS_AO_VIVO = (
    "lancamento_injetado_aluguel",
    "terrenos_pagina_completa",
    "comercio_pagina_completa",
    "teto_de_pagina",
    "fallback_slug_inexistente",
)

#: Fixtures do lote de 2026-12-12 (nível cidade, D121).
CASOS_CIDADE = ("cidade_com_expansao", "cidade_sem_expansao")


def _paginas(pasta: Path) -> list[Path]:
    return sorted(pasta.rglob("*.html"))


def _achar_props(objetos: list[Any]) -> list[dict[str, Any]]:
    """Dicionários que têm a chave ``ads`` (o objeto de props da listagem)."""
    achados: list[dict[str, Any]] = []

    def visitar(o: Any) -> None:
        if isinstance(o, dict):
            # o objeto de props da listagem (o ``topoVipSelection`` também tem ``ads``, vazio)
            if isinstance(o.get("ads"), list) and ("totalOfAds" in o or "pageIndex" in o):
                achados.append(o)
            for v in o.values():
                visitar(v)
        elif isinstance(o, list):
            for v in o:
                visitar(v)

    for objeto in objetos:
        visitar(objeto)
    return achados


def _chaves_fora(valor: Any, permitidas: tuple[str, ...], onde: str) -> list[str]:
    if not isinstance(valor, Mapping):
        return []
    return [f"{onde}: chave fora da lista de permissão: {k}" for k in valor if k not in permitidas]


def _problemas_item(item: Mapping[str, Any]) -> list[str]:
    problemas = _chaves_fora(item, CAMPOS_ITEM, "item")
    problemas += _chaves_fora(item.get("locationDetails"), CAMPOS_LOCALIZACAO, "locationDetails")
    props = item.get("properties")
    for p in props if isinstance(props, list) else []:
        problemas += _chaves_fora(p, CAMPOS_PROPRIEDADE, "properties")
        if isinstance(p, Mapping) and p.get("name") not in PROPRIEDADES_PERMITIDAS:
            problemas.append(f"properties: nome fora da lista de permissão: {p.get('name')}")
        if (
            isinstance(p, Mapping)
            and p.get("name") == PROPRIEDADE_CONSTRUTORA
            and p.get("value") != MARCADOR_CONSTRUTORA
        ):
            problemas.append("properties: nome da construtora sem marcador")
    imagens = item.get("images")
    if isinstance(imagens, list):
        if len(imagens) > 1:
            problemas.append("images: mais de uma imagem")
        for img in imagens:
            problemas += _chaves_fora(img, CAMPOS_IMAGEM, "images")
    list_id = item.get("listId")
    if not isinstance(list_id, int) or list_id < ID_FIXTURE_INICIAL:
        problemas.append(f"listId fora da faixa de fixture: {list_id!r}")
    return problemas


def _problemas_pii(html: str, objetos: list[Any]) -> list[str]:
    problemas: list[str] = []
    for obj in objetos:
        for caminho, texto in percorrer_strings(obj):
            so_url = caminho.rsplit(".", 1)[-1] in CAMPOS_URL
            for tipo in detectar_pii(texto, so_urls=so_url):
                problemas.append(f"{tipo} em {caminho}: {texto[:60]!r}")
    # O que está fora do payload (a casca do HTML) também não pode ter nada.
    casca = re.sub(r'self\.__next_f\.push\(\[1,".*?"\]\)', "", html, flags=re.S)
    for tipo in detectar_pii(casca):
        problemas.append(f"{tipo} na casca do HTML")
    return problemas


def verificar_pagina(caminho: Path) -> list[str]:
    """Aplica as 5 regras a um ``page.html``; lista vazia = fixture anônima."""
    problemas: list[str] = []
    if caminho.stat().st_size > LIMITE_BYTES:
        problemas.append(f"arquivo maior que {LIMITE_BYTES} bytes")
    if not caminho.with_suffix(".meta.json").is_file():
        problemas.append("falta o .meta.json")
    html = caminho.read_text(encoding="utf-8")
    objetos = rsc_objetos(html)
    todas = _achar_props(objetos)
    if not todas:
        return [*problemas, "payload sem o array ads"]
    for props in todas:
        problemas += _chaves_fora(props, CAMPOS_TOPO, "props")
        problemas += _chaves_fora(props.get("expansionLoc"), CAMPOS_EXPANSAO, "expansionLoc")
        for item in props["ads"]:
            if not isinstance(item, Mapping):
                problemas.append("elemento de ads que não é objeto")
            elif item.get("listId") is None and "advertisingId" in item:
                problemas += _chaves_fora(item, CAMPOS_SLOT, "slot")
            else:
                problemas += _problemas_item(item)
    return problemas + _problemas_pii(html, objetos)


# ----------------------------------------------------------------- as fixtures reais


def test_ha_fixtures_para_verificar() -> None:
    nomes = {p.parent.name for p in _paginas(PASTA_FIXTURES)}
    assert {"aluguel_pagina_completa", "venda_pagina_completa", "slot_sem_listid"} <= nomes
    assert set(CASOS_AO_VIVO) <= nomes
    assert set(CASOS_CIDADE) <= nomes


@pytest.mark.parametrize("pagina", _paginas(PASTA_FIXTURES), ids=lambda p: p.parent.name)
def test_fixture_anonimizada(pagina: Path) -> None:
    assert verificar_pagina(pagina) == []


@pytest.mark.parametrize("pagina", _paginas(PASTA_FIXTURES), ids=lambda p: p.parent.name)
def test_meta_da_fixture_e_coerente(pagina: Path) -> None:
    meta = json.loads(pagina.with_suffix(".meta.json").read_text(encoding="utf-8"))
    for chave in ("versao_redutor", "caso", "sintetico", "data_captura", "itens", "slots"):
        assert chave in meta, chave
    assert meta["caso"] == pagina.parent.name
    props = _achar_props(rsc_objetos(pagina.read_text(encoding="utf-8")))[0]
    com_id = [a for a in props["ads"] if a.get("listId") is not None]
    assert meta["itens"] == len(com_id)
    assert meta["slots"] == len(props["ads"]) - len(com_id)
    # parâmetros da busca: só caminho e consulta, sem host, cookie ou cabeçalho
    if meta.get("parametros_busca"):
        assert set(meta["parametros_busca"]) == {"caminho", "consulta"}


@pytest.mark.parametrize("caso", ["aluguel_pagina_completa", "venda_pagina_completa"])
def test_paginas_completas_tem_50_itens_e_7_slots(caso: str) -> None:
    pagina = PASTA_FIXTURES / caso / "page.html"
    props = _achar_props(rsc_objetos(pagina.read_text(encoding="utf-8")))
    maior = max(props, key=lambda p: len(p["ads"]))
    com_id = [a for a in maior["ads"] if a.get("listId") is not None]
    assert (len(com_id), len(maior["ads"]) - len(com_id)) == (50, 7)
    assert maior["pageSize"] == 50
    assert maior["totalOfAds"] > 50


# ----------------------------------------------------------------- o detector detecta


def _fixture_minima(pasta: Path, ads: list[dict[str, Any]], *, meta: bool = True) -> Path:
    pasta.mkdir(parents=True, exist_ok=True)
    html = montar_html(ads, total=len(ads), tamanho=50, indice=1, categoria="1002")
    pagina = pasta / "page.html"
    pagina.write_text(html, encoding="utf-8")
    if meta:
        (pasta / "page.meta.json").write_text("{}", encoding="utf-8")
    return pagina


def _item_ok(**mudancas: Any) -> dict[str, Any]:
    item: dict[str, Any] = {
        "listId": ID_FIXTURE_INICIAL,
        "url": "https://sp.fixture.invalid/regiao/imoveis/apartamento-9000000001",
        "subject": "Apartamento com 2 quartos",
        "priceValue": "R$ 2.500",
        "listingCategoryId": "1002",
        "properties": [{"name": "rooms", "value": "2", "label": "Quartos"}],
        "location": "Santos, Boqueirão",
        "locationDetails": {"municipality": "Santos", "neighbourhood": "Boqueirão", "uf": "SP"},
        "date": 1796348693,
        "images": [{"original": "https://img.fixture.invalid/1.jpg"}],
    }
    item.update(mudancas)
    return item


def test_detector_aceita_fixture_limpa(tmp_path: Path) -> None:
    pagina = _fixture_minima(tmp_path / "ok", [_item_ok(), {"advertisingId": "fixture-slot-1"}])
    assert verificar_pagina(pagina) == []


@pytest.mark.parametrize(
    ("mudanca", "trecho"),
    [
        ({"olxPay": {"transactionalSellerName": "Fulano"}}, "chave fora da lista"),
        ({"ddd": "11"}, "chave fora da lista"),
        ({"subject": "Ligue (11) 98765-4321 agora"}, "telefone"),
        ({"subject": "Ligue 11987654321"}, "telefone"),
        ({"subject": "contato joao.silva@exemplo.com"}, "email"),
        ({"subject": "CPF 123.456.789-09"}, "cpf_cnpj"),
        ({"subject": "CNPJ 12.345.678/0001-95"}, "cpf_cnpj"),
        ({"subject": "veja www.exemplo.com.br/anuncio"}, "url"),
        ({"subject": "veja https://olx.com.br/x"}, "url"),
        ({"location": "Santos CRECI 12345-F"}, "creci"),
        ({"url": "https://sp.olx.com.br/regiao/imoveis/x-1558336585"}, "url"),
        ({"images": [{"original": "https://img.olx.com.br/images/39/1.jpg"}]}, "url"),
        ({"images": [{"original": "https://img.fixture.invalid/1.jpg"}] * 2}, "mais de uma"),
        ({"listId": 1558336585}, "listId fora da faixa"),
        ({"listId": 8_999_999_999}, "listId fora da faixa"),
        ({"properties": [{"name": "re_features", "value": "x", "label": "y"}]}, "nome fora"),
        (
            {"locationDetails": {"municipality": "Santos", "ddd": "13"}},
            "chave fora da lista",
        ),
        (
            {"properties": [{"name": PROPRIEDADE_CONSTRUTORA, "value": "Construtora X"}]},
            "construtora sem marcador",
        ),
        (
            {"properties": [{"name": "property_developer_logo", "value": "x", "label": "y"}]},
            "nome fora",
        ),
    ],
)
def test_detector_reprova_violacao_injetada(
    tmp_path: Path, mudanca: dict[str, Any], trecho: str
) -> None:
    pagina = _fixture_minima(tmp_path / "ruim", [_item_ok(**mudanca)])
    problemas = verificar_pagina(pagina)
    assert any(trecho in p for p in problemas), problemas


def test_detector_reprova_arquivo_grande(tmp_path: Path) -> None:
    ads = [_item_ok(listId=ID_FIXTURE_INICIAL + n) for n in range(400)]
    pagina = _fixture_minima(tmp_path / "grande", ads)
    assert pagina.stat().st_size > LIMITE_BYTES
    assert any("maior que" in p for p in verificar_pagina(pagina))


def test_detector_reprova_meta_ausente(tmp_path: Path) -> None:
    pagina = _fixture_minima(tmp_path / "semmeta", [_item_ok()], meta=False)
    assert any("meta.json" in p for p in verificar_pagina(pagina))


def test_detector_reprova_expansao_com_texto(tmp_path: Path) -> None:
    pasta = tmp_path / "expansao"
    pasta.mkdir()
    html = montar_html([_item_ok()], total=1, tamanho=50, indice=1, categoria="1001")
    marca = '\\"expansionLoc\\":{\\"index\\":1,\\"title\\":\\"Expandimos\\"},'
    html = html.replace('\\"pageType\\"', marca + '\\"pageType\\"', 1)
    (pasta / "page.html").write_text(html, encoding="utf-8")
    (pasta / "page.meta.json").write_text("{}", encoding="utf-8")
    assert any("expansionLoc" in p for p in verificar_pagina(pasta / "page.html"))


def test_detector_reprova_slot_com_campo_extra(tmp_path: Path) -> None:
    pagina = _fixture_minima(tmp_path / "slot", [{"advertisingId": "x", "segredo": "y"}])
    assert any("slot" in p for p in verificar_pagina(pagina))


def test_detector_reprova_canonica_fora_da_fixture(tmp_path: Path) -> None:
    pasta = tmp_path / "canonica"
    pasta.mkdir()
    html = montar_html(
        [_item_ok()],
        total=1,
        tamanho=50,
        indice=1,
        categoria="1002",
        canonica="https://www.olx.com.br/imoveis/aluguel",
    )
    (pasta / "page.html").write_text(html, encoding="utf-8")
    (pasta / "page.meta.json").write_text("{}", encoding="utf-8")
    assert any("url em" in p and "canonicalUrl" in p for p in verificar_pagina(pasta / "page.html"))


def test_detector_reprova_url_na_casca_do_html(tmp_path: Path) -> None:
    pagina = _fixture_minima(tmp_path / "casca", [_item_ok()])
    pagina.write_text(
        pagina.read_text(encoding="utf-8").replace(
            "<title>", '<link href="https://static.olx.com.br/x.js"><title>'
        ),
        encoding="utf-8",
    )
    assert any("casca" in p for p in verificar_pagina(pagina))


@pytest.mark.parametrize(
    "texto",
    [
        "R$ 6.500,00/mês",
        "R$ 2.000.000,00",
        "R$ 12.345.678",
        "105m²",
        "Casa com 4 quartos, 227 m² - venda por R$ 1.855.000 ou aluguel por R$ 8.320/ano",
        "https://img.fixture.invalid/9000000001.jpg",
        "https://sp.fixture.invalid/regiao/imoveis/casa-9000000001",
    ],
)
def test_detector_nao_acusa_texto_normal(texto: str) -> None:
    assert detectar_pii(texto) == []


# ----------------------------------------------------------------- limpeza e redutor


@pytest.mark.parametrize(
    ("entrada", "esperado"),
    [
        ("Ligue (11) 98765-4321", "Ligue [TEL]"),
        ("zap 11 98765 4321", "zap [TEL]"),
        ("fale: joao@exemplo.com.br", "fale: [EMAIL]"),
        ("CPF 123.456.789-09", "CPF [DOC]"),
        ("CNPJ 12.345.678/0001-95", "CNPJ [DOC]"),
        ("site www.exemplo.com.br", "site [URL]"),
        ("veja https://exemplo.com/a?b=1", "veja [URL]"),
        ("Creci 12345-F corretor", "[CRECI] corretor"),
        ("2 dormitórios, 105 m² por R$ 6.500,00", "2 dormitórios, 105 m² por R$ 6.500,00"),
    ],
)
def test_limpar_texto(entrada: str, esperado: str) -> None:
    assert limpar_texto(entrada) == esperado
    assert detectar_pii(limpar_texto(entrada)) == []


def test_limpar_texto_remove_o_nome_do_vendedor() -> None:
    assert (
        limpar_texto("AQUI NA ANNE LOPES CORRETORA!", "Anne Lopes")
        == "AQUI NA [VENDEDOR] CORRETORA!"
    )
    assert limpar_texto("sem nome", "Ana") == "sem nome"  # nomes curtos demais são ignorados
    assert limpar_texto("texto", None) == "texto"


def test_limpar_texto_remove_o_nome_da_construtora() -> None:
    assert (
        limpar_texto("CONVIVA PIRATININGA II", construtora="Conviva")
        == f"{MARCADOR_CONSTRUTORA} PIRATININGA II"
    )
    # só palavra inteira: "CEU" não some de "CEUS" nem de "LICEU"
    assert limpar_texto("CEUS DO LICEU", construtora="CEU") == "CEUS DO LICEU"


def test_reescrever_canonica_mantem_o_caminho() -> None:
    assert (
        reescrever_canonica("https://www.olx.com.br/imoveis/aluguel/estado-sp")
        == "https://www.fixture.invalid/imoveis/aluguel/estado-sp"
    )
    assert reescrever_canonica("https://exemplo.com/a?b=1") == "https://fixture.invalid/a?b=1"


def _html_bruto_sintetico(ids: list[int], *, extra_slot: bool = True) -> str:
    """Página parecida com a real (campos a mais, vendedor, telefone, fotos) e só inventada."""
    ads: list[dict[str, Any]] = []
    for n, real in enumerate(ids):
        ads.append(
            {
                "subject": f"Apto {n} - ligue (11) 98765-4321 ou a@b.com Creci 123 Fulano de Tal",
                "priceValue": "R$ 2.500",
                "oldPrice": None,
                "professionalAd": True,
                "listId": real,
                "lastBumpAgeSecs": "0",
                "categoryName": "Apartamentos",
                "fixedOnTop": False,
                "isFavorited": False,
                "hasRealEstateHighlight": False,
                "images": [
                    {"original": f"https://img.olx.com.br/images/{real}.jpg", "originalWebp": "w"},
                    {"original": "https://img.olx.com.br/images/outra.jpg", "originalWebp": "w"},
                ],
                "location": "Santos, Boqueirão",
                "properties": [
                    {"name": "rooms", "value": "2", "label": "Quartos"},
                    {"name": "re_features", "value": "Piscina", "label": "Detalhes"},
                ],
                "olxPay": {"transactionalSellerName": "Fulano de Tal"},
                "locationDetails": {"municipality": "Santos", "ddd": "13", "uf": "SP"},
                "listingCategoryId": "1002",
                "url": f"https://sp.olx.com.br/regiao/imoveis/apartamento-{n}-{real}",
                "date": 1796348693,
                "position": n,
            }
        )
        if extra_slot and n == 0:
            ads.append({"advertisingId": "advertising-desktop-listing-main-1", "deviceType": "d"})
    props = {"ads": ads, "pageIndex": 1, "totalOfAds": 1234, "pageSize": 50}
    arvore = json.dumps(["$", "$L38", None, props], ensure_ascii=False, separators=(",", ":"))
    linha = "20:" + arvore + "\n"
    literal = json.dumps(linha, ensure_ascii=False)[1:-1]
    return f'<html><body><script>self.__next_f.push([1,"{literal}"])</script></body></html>'


def test_redutor_gera_fixture_anonima(tmp_path: Path) -> None:
    tabela: dict[int, int] = {}
    r = reduzir_html(_html_bruto_sintetico([1558000001, 1558000002]), tabela)
    assert (r.itens, r.slots) == (2, 1)
    assert tabela == {1558000001: ID_FIXTURE_INICIAL, 1558000002: ID_FIXTURE_INICIAL + 1}
    pasta = tmp_path / "sint"
    pasta.mkdir()
    (pasta / "page.html").write_text(r.html, encoding="utf-8")
    (pasta / "page.meta.json").write_text(json.dumps(r.meta), encoding="utf-8")
    assert verificar_pagina(pasta / "page.html") == []
    # o texto da saída não guarda nada do que foi cortado
    for proibido in ("olxPay", "Fulano", "98765", "a@b.com", "olx.com.br", "position", "ddd"):
        assert proibido not in r.html
    props = _achar_props(rsc_objetos(r.html))[0]
    assert props["totalOfAds"] == 1234
    assert props["pageSize"] == 50
    primeiro, slot = props["ads"][0], props["ads"][1]
    assert slot == {"advertisingId": "fixture-slot-1", "deviceType": "d"}
    assert primeiro["subject"] == "Apto 0 - ligue [TEL] ou [EMAIL] [CRECI] [VENDEDOR]"
    assert primeiro["url"].endswith("-9000000001")
    assert primeiro["url"].startswith("https://sp.fixture.invalid/regiao/imoveis/")
    assert "tel" in primeiro["url"]  # slug refeito a partir do título limpo
    assert primeiro["images"] == [
        {
            "original": "https://img.fixture.invalid/9000000001.jpg",
            "originalWebp": "https://img.fixture.invalid/9000000001.webp",
        }
    ]
    assert [p["name"] for p in primeiro["properties"]] == ["rooms"]
    assert "ddd" not in primeiro["locationDetails"]


def _html_com_lancamento(canonica: str) -> str:
    """Página sintética com um lançamento injetado (D87) e o ``canonicalUrl`` no payload."""
    html = _html_bruto_sintetico([1558000001, 1558000002], extra_slot=False)
    literal = re.search(r'push\(\[1,"(.*?)"\]\)', html, re.S)
    assert literal
    linha: str = json.loads('"' + literal.group(1) + '"')
    _, _, corpo = linha.partition(":")
    arvore = json.loads(corpo)
    props = arvore[3]
    props["canonicalUrl"] = canonica
    lancamento = props["ads"][1]
    lancamento["subject"] = "CONVIVA PIRATININGA II"
    lancamento["properties"] += [
        {"name": PROPRIEDADE_CONSTRUTORA, "value": "CONVIVA", "label": "Nome da construtora"},
        {"name": "property_developer_logo", "value": "https://cdn.exemplo.com/l.gif", "label": "x"},
    ]
    novo = "20:" + json.dumps(arvore, ensure_ascii=False, separators=(",", ":")) + "\n"
    return html.replace(literal.group(1), json.dumps(novo, ensure_ascii=False)[1:-1])


def test_redutor_troca_o_nome_da_construtora_e_reescreve_a_canonica(tmp_path: Path) -> None:
    html = _html_com_lancamento("https://www.olx.com.br/imoveis/aluguel")
    r = reduzir_html(html, {}, manter_canonica=True)
    pasta = tmp_path / "lanc"
    pasta.mkdir()
    (pasta / "page.html").write_text(r.html, encoding="utf-8")
    (pasta / "page.meta.json").write_text(json.dumps(r.meta), encoding="utf-8")
    assert verificar_pagina(pasta / "page.html") == []
    for proibido in ("CONVIVA", "conviva", "property_developer_logo", "olx.com.br", "exemplo"):
        assert proibido not in r.html
    props = _achar_props(rsc_objetos(r.html))[0]
    assert props["canonicalUrl"] == "https://www.fixture.invalid/imoveis/aluguel"
    lancamento = props["ads"][1]
    assert lancamento["subject"] == f"{MARCADOR_CONSTRUTORA} PIRATININGA II"
    construtora = [p for p in lancamento["properties"] if p["name"] == PROPRIEDADE_CONSTRUTORA]
    assert construtora == [
        {
            "name": PROPRIEDADE_CONSTRUTORA,
            "value": MARCADOR_CONSTRUTORA,
            "label": "Nome da construtora",
        }
    ]
    # sem pedir, a canônica não entra (o lote das PoCs continua igual, D93)
    sem = reduzir_html(html, {})
    assert "canonicalUrl" not in _achar_props(rsc_objetos(sem.html))[0]


def test_redutor_e_deterministico() -> None:
    html = _html_bruto_sintetico([1558000001, 1558000002, 1558000003])
    a = reduzir_html(html, {}, caso="x", data_captura="2026-12-03")
    b = reduzir_html(html, {}, caso="x", data_captura="2026-12-03")
    assert a.html == b.html
    assert a.meta == b.meta
    assert a.html.encode("utf-8") == b.html.encode("utf-8")


def test_redutor_troca_de_ids_e_consistente_no_lote() -> None:
    tabela: dict[int, int] = {}
    pagina1 = reduzir_html(_html_bruto_sintetico([1558000001, 1558000002]), tabela)
    pagina2 = reduzir_html(_html_bruto_sintetico([1558000002, 1558000009]), tabela)
    ids1 = [a["listId"] for a in _achar_props(rsc_objetos(pagina1.html))[0]["ads"] if "listId" in a]
    ids2 = [a["listId"] for a in _achar_props(rsc_objetos(pagina2.html))[0]["ads"] if "listId" in a]
    # o id repetido entre as páginas continua repetido; o novo ganha o próximo número
    assert ids1 == [ID_FIXTURE_INICIAL, ID_FIXTURE_INICIAL + 1]
    assert ids2 == [ID_FIXTURE_INICIAL + 1, ID_FIXTURE_INICIAL + 2]
    assert len(tabela) == 3


def test_saida_e_lida_como_o_extrator_rsc_json_da_poc() -> None:
    """Mesma leitura da PoC-2: regex do push, ``json.loads`` e maior array ``"ads":[``."""
    r = reduzir_html(_html_bruto_sintetico([1558000001, 1558000002]), {})
    partes = [
        json.loads('"' + m.group(1) + '"')
        for m in re.finditer(r'self\.__next_f\.push\(\[1,"(.*?)"\]\)</script>', r.html, re.S)
    ]
    texto = "".join(partes)
    inicio = texto.index('"ads":[') + len('"ads":')
    ads, _ = json.JSONDecoder().raw_decode(texto, inicio)
    assert len(ads) == 3


# ----------------------------------------------------------------- lote ao vivo (D93)


def _props_e_meta(caso: str) -> tuple[dict[str, Any], dict[str, Any]]:
    pagina = PASTA_FIXTURES / caso / "page.html"
    props = _achar_props(rsc_objetos(pagina.read_text(encoding="utf-8")))[0]
    meta = json.loads(pagina.with_suffix(".meta.json").read_text(encoding="utf-8"))
    return props, meta


@pytest.mark.parametrize("caso", CASOS_AO_VIVO)
def test_lote_ao_vivo_registra_o_pedido_e_os_injetados(caso: str) -> None:
    props, meta = _props_e_meta(caso)
    assert meta["data_captura"] == "2026-12-10"
    assert meta["exercita"]
    assert meta["parametros_busca"]["caminho"].startswith("/imoveis/")
    assert props["pageIndex"] == meta["pagina"]
    assert props["canonicalUrl"].startswith("https://www.fixture.invalid/")
    # os 7 lançamentos injetados (D87), nas mesmas posições de toda listagem (D89)
    itens = [a for a in props["ads"] if a.get("listId") is not None]
    injetados = [
        n
        for n, a in enumerate(itens)
        if any(p["name"] == PROPRIEDADE_CONSTRUTORA for p in a["properties"])
    ]
    assert injetados == meta["posicoes_injetados"] == [6, 13, 20, 27, 34, 41, 48]
    assert [itens[n]["listId"] for n in injetados] == meta["ids_injetados"]


def test_teto_de_pagina_devolve_indice_diferente_do_pedido() -> None:
    props, meta = _props_e_meta("teto_de_pagina")
    assert meta["parametros_busca"]["consulta"] == {"o": "101"}
    assert (meta["pagina_pedida"], props["pageIndex"]) == (101, 100)  # D91


def test_fallback_serve_canonica_que_nao_prefixa_o_pedido() -> None:
    props, meta = _props_e_meta("fallback_slug_inexistente")
    canonico = props["canonicalUrl"].removeprefix("https://www.fixture.invalid")
    assert canonico == meta["caminho_canonico"] == "/imoveis/aluguel"
    assert "cidade-inexistente-xyz" in meta["parametros_busca"]["caminho"]
    # D90: a canônica difere do pedido. Atenção: ela é prefixo LITERAL do caminho pedido,
    # então um ``startswith`` simples não pega este fallback.
    assert canonico != meta["parametros_busca"]["caminho"]
    assert meta["parametros_busca"]["caminho"].startswith(canonico + "/")
    # contraste: nas outras páginas do lote a canônica é o próprio caminho pedido
    for caso in set(CASOS_AO_VIVO) - {"fallback_slug_inexistente"}:
        _, outro = _props_e_meta(caso)
        assert outro["caminho_canonico"] == outro["parametros_busca"]["caminho"]


@pytest.mark.parametrize(
    ("caso", "categoria"),
    [("terrenos_pagina_completa", "1100"), ("comercio_pagina_completa", "1120")],
)
def test_terrenos_e_comercio_tem_a_categoria_da_pagina_nos_injetados(
    caso: str, categoria: str
) -> None:
    props, meta = _props_e_meta(caso)
    assert props["selectedCategoryCode"] == categoria
    itens = [a for a in props["ads"] if a.get("listId") is not None]
    assert {a["listingCategoryId"] for a in itens} == {categoria}
    tipos = {
        a["listId"]: next(
            (p["value"] for p in a["properties"] if p["name"] == "real_estate_type"), None
        )
        for a in itens
    }
    # os injetados são apartamentos à venda (D88: tipo_conflitante em terrenos)
    assert {tipos[i] for i in meta["ids_injetados"]} == {"Venda - apartamento padrão"}
    resto = {t for i, t in tipos.items() if i not in meta["ids_injetados"]}
    assert resto == ({"Terrenos"} if categoria == "1100" else {None})


# ----------------------------------------------------------------- lote por cidade (D121)


@pytest.mark.parametrize("caso", CASOS_CIDADE)
def test_lote_por_cidade_registra_o_pedido(caso: str) -> None:
    props, meta = _props_e_meta(caso)
    assert meta["data_captura"] == "2026-12-12"
    assert meta["exercita"]
    caminho = meta["parametros_busca"]["caminho"]
    assert caminho.startswith("/imoveis/venda/casas/estado-")
    # D121 item 1: a OLX respeitou a cidade pedida (canônico igual ao pedido)
    assert props["canonicalUrl"] == "https://www.fixture.invalid" + caminho
    assert meta["caminho_canonico"] == caminho
    itens = [a for a in props["ads"] if a.get("listId") is not None]
    municipios = [a["locationDetails"]["municipality"] for a in itens]
    indice = meta["indice_expansao"]
    if indice is None:
        assert "expansionLoc" not in props
        assert len(set(municipios)) == 1
    else:
        # D121 item 3: antes do índice, só a cidade pedida; dali em diante, outras
        assert props["expansionLoc"] == {"index": indice}
        assert len(set(municipios[:indice])) == 1
        assert municipios[0] not in municipios[indice:]
    assert meta["itens_da_cidade_pedida"] == (indice if indice is not None else len(itens))
