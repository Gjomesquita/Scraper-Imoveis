"""Reduz e anonimiza o HTML bruto da OLX para virar fixture de teste (decisão D41).

Entrada: HTML bruto com o payload RSC (``self.__next_f.push([1,"..."])``). Saída: um HTML
mínimo no mesmo formato, mais um ``.meta.json``. A mesma entrada gera sempre a mesma saída,
byte a byte. Regras (``docs/plano/08-proposta-anonimizacao-fixtures.md``):

1. lista de permissão de campos por item (o que não está nela é descartado);
2. limpeza de texto livre (``subject`` e ``location``): telefone, e-mail, CPF/CNPJ, URL, CRECI;
3. ``listId`` trocado por id de fixture (``9000000001`` em diante, pela ordem de aparição no
   lote), com a mesma troca no fim da ``url`` e no slug do título; a tabela real -> fixture
   fica FORA do git (``verticals/imoveis/tests/fixtures/raw/``);
4. só a primeira foto, com URL trocada por ``https://img.fixture.invalid/<n>.jpg|.webp``;
5. slots de publicidade (sem ``listId``) ficam só com ``advertisingId`` trocado por marcador;
6. (D93) o nome da construtora (``property_developer_name``) é texto livre: o valor vira
   ``[CONSTRUTORA]`` e o nome some do título; ``canonicalUrl`` (só nos lotes ao vivo)
   mantém o caminho e troca o host por ``*.fixture.invalid``;
7. (D121) a marca de expansão da região (``expansionLoc``, só no lote de 2026-12-12) fica só
   com ``index``.

O ``regerar`` processa primeiro o lote das PoCs (D41), depois o lote da verificação ao vivo
de 2026-12-10 (D93) e por fim o de 2026-12-12 (nível cidade, D121), continuando a mesma tabela
de ids: as fixtures dos lotes anteriores não mudam.

Uso (a partir da raiz do repositório)::

    uv run python scripts/reduzir_fixture.py regerar          # gera tudo em olx/ e raw/
    uv run python scripts/reduzir_fixture.py reduzir ENTRADA.html --saida PASTA --tabela T.json

O módulo é importável: ``reduzir_html(html, tabela)`` e ``detectar_pii(texto)`` são usados
pelo teste de contrato ``tests/test_fixtures_anonimas.py``.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import re
import sys
import unicodedata
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlsplit

VERSAO_REDUTOR = "1.0.0"

#: Primeiro id de fixture; todo ``listId`` das fixtures é >= a este valor.
ID_FIXTURE_INICIAL = 9_000_000_001

#: Domínio reservado (RFC 2606): nenhuma URL de fixture resolve para a rede real.
DOMINIO_FIXTURE = "fixture.invalid"
DOMINIO_IMAGENS = f"img.{DOMINIO_FIXTURE}"

#: Máximo de slots de publicidade mantidos por página.
MAX_SLOTS = 10

log = logging.getLogger("reduzir_fixture")

# ----------------------------------------------------------------- lista de permissão

#: Campos de item mantidos (seção 1 da proposta). Qualquer outro é descartado.
CAMPOS_ITEM: tuple[str, ...] = (
    "listId",
    "url",
    "subject",
    "priceValue",
    "oldPrice",
    "listingCategoryId",
    "properties",
    "location",
    "locationDetails",
    "date",
    "lastBumpAgeSecs",
    "isFeatured",
    "hasRealEstateHighlight",
    "fixedOnTop",
    "professionalAd",
    "images",
)
#: Das ``properties``, só as que a spec lê.
PROPRIEDADES_PERMITIDAS: tuple[str, ...] = (
    "condominio",
    "iptu",
    "size",
    "rooms",
    "bathrooms",
    "garage_spaces",
    "real_estate_type",
    # D93: sinal do lançamento injetado (D87); o valor (nome da construtora) vira marcador.
    "property_developer_name",
)
#: Propriedade cujo valor é o nome da construtora (texto livre, D93).
PROPRIEDADE_CONSTRUTORA = "property_developer_name"
MARCADOR_CONSTRUTORA = "[CONSTRUTORA]"
CAMPOS_PROPRIEDADE: tuple[str, ...] = ("name", "value", "label")
#: ``locationDetails`` sem ``ddd``.
CAMPOS_LOCALIZACAO: tuple[str, ...] = ("municipality", "neighbourhood", "uf")
CAMPOS_IMAGEM: tuple[str, ...] = ("original", "originalWebp")
CAMPOS_SLOT: tuple[str, ...] = ("advertisingId", "deviceType")
#: Chaves do objeto de props que carrega ``ads`` (as que o extrator e a paginação usam).
CAMPOS_TOPO: tuple[str, ...] = (
    "ads",
    "pageIndex",
    "totalOfAds",
    "pageSize",
    "topoVipSelection",
    "selectedCategoryCode",
    "pageType",
    # D93: URL canônica da página servida (D90), com o host trocado por ``*.fixture.invalid``.
    "canonicalUrl",
    # D121: marca de expansão da região (só com ``CAMPOS_EXPANSAO``).
    "expansionLoc",
)
#: ``expansionLoc`` só com o índice onde a expansão começa (D121); título e texto saem.
CAMPOS_EXPANSAO: tuple[str, ...] = ("index",)

# ----------------------------------------------------------------- limpeza de texto livre

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_URL_ESQUEMA = re.compile(r"(?i)(?:https?://|www\.)[^\s\"'<>\])]+")
_URL_NUA = re.compile(
    r"(?i)(?<![\w@.-])(?:[a-z0-9-]+\.)+(?:com|net|org|br|io|app|me|co|info|biz)\b(?:/[^\s\"'<>]*)?"
)
_CNPJ = re.compile(r"(?<!\d)\d{2}\.?\d{3}\.?\d{3}/?\d{4}-?\d{2}(?!\d)")
_CPF = re.compile(r"(?<!\d)\d{3}\.?\d{3}\.?\d{3}-?\d{2}(?!\d)")
_CRECI = re.compile(r"(?i)\bcreci\b[\s:.\-nº°#]*(?:[A-Za-z]{1,2}[-\s]?)?\d[\d./-]*(?:[A-Za-z]\b)?")
_TEL = re.compile(r"(?<![\w.])(?:\+?55[\s.-]?)?(?:\(\d{2}\)|\d{2})[\s.-]?9?\d{4}[\s.-]?\d{4}(?!\w)")
#: Para o detector: "creci" seguido de número em qualquer formato.
_CRECI_DETECTA = re.compile(r"(?i)\bcreci\b[^\d\n]{0,12}\d")


def _host_de_fixture(host: str | None) -> bool:
    return bool(host) and (host == DOMINIO_FIXTURE or str(host).endswith("." + DOMINIO_FIXTURE))


def _url_fora_da_fixture(achado: str) -> bool:
    """True se a URL achada não aponta para ``*.fixture.invalid``."""
    bruto = achado if re.match(r"(?i)https?://", achado) else "http://" + achado
    try:
        host = urlsplit(bruto).hostname
    except ValueError:
        return True
    return not _host_de_fixture(host)


def limpar_texto(texto: str, vendedor: str | None = None, *, construtora: str | None = None) -> str:
    """Troca por marcadores telefone, e-mail, CPF/CNPJ, URL e CRECI do texto livre.

    Se ``vendedor`` (nome do anunciante, de ``olxPay``) aparecer no texto, vira ``[VENDEDOR]``.
    Se ``construtora`` (``property_developer_name``, D93) aparecer como palavra inteira, vira
    ``[CONSTRUTORA]``.
    """
    if vendedor and len(vendedor.strip()) >= 4:
        texto = re.sub(re.escape(vendedor.strip()), "[VENDEDOR]", texto, flags=re.IGNORECASE)
    if construtora and len(construtora.strip()) >= 2:
        padrao = rf"(?<!\w){re.escape(construtora.strip())}(?!\w)"
        texto = re.sub(padrao, MARCADOR_CONSTRUTORA, texto, flags=re.IGNORECASE)
    texto = _EMAIL.sub("[EMAIL]", texto)
    texto = _URL_ESQUEMA.sub("[URL]", texto)
    texto = _URL_NUA.sub("[URL]", texto)
    texto = _CNPJ.sub("[DOC]", texto)
    texto = _CPF.sub("[DOC]", texto)
    texto = _CRECI.sub("[CRECI]", texto)
    return _TEL.sub("[TEL]", texto)


def detectar_pii(texto: str, *, so_urls: bool = False) -> list[str]:
    """Lista os tipos de dado pessoal/externo achados em ``texto`` (vazia se limpo).

    Com ``so_urls=True`` (campos que já são URL, como ``url`` e ``images``) só confere se a
    URL aponta para ``*.fixture.invalid``; telefone e documento não fazem sentido ali.
    """
    achados: list[str] = []
    for m in _URL_ESQUEMA.finditer(texto):
        if _url_fora_da_fixture(m.group()):
            achados.append("url")
    for m in _URL_NUA.finditer(texto):
        if _url_fora_da_fixture(m.group()):
            achados.append("url")
    if _EMAIL.search(texto):
        achados.append("email")
    if so_urls:
        return sorted(set(achados))
    # URLs já conferidas acima; o id numérico no fim delas não é telefone nem documento.
    resto = _URL_ESQUEMA.sub(" ", texto)
    if _CNPJ.search(resto) or _CPF.search(resto):
        achados.append("cpf_cnpj")
    if _CRECI_DETECTA.search(resto):
        achados.append("creci")
    if _TEL.search(resto):
        achados.append("telefone")
    return sorted(set(achados))


def slugificar(texto: str) -> str:
    """Slug no estilo da OLX: minúsculas, sem acento, não alfanumérico vira hífen."""
    sem_acento = "".join(
        c for c in unicodedata.normalize("NFD", texto) if not unicodedata.combining(c)
    )
    slug = re.sub(r"[^a-z0-9]+", "-", sem_acento.lower()).strip("-")
    return slug[:100].rstrip("-")


# ----------------------------------------------------------------- leitura do payload RSC

_PUSH = re.compile(r'self\.__next_f\.push\(\[1,"(.*?)"\]\)</script>', re.S)
_DECODER = json.JSONDecoder()


def rsc_texto(html: str) -> str:
    """Junta os pedaços ``self.__next_f.push([1,"..."])`` decodificados (como o extrator)."""
    partes: list[str] = []
    for m in _PUSH.finditer(html):
        try:
            partes.append(json.loads('"' + m.group(1) + '"'))
        except json.JSONDecodeError:
            continue
    return "".join(partes)


def rsc_objetos(html: str) -> list[Any]:
    """Objetos JSON das linhas ``<id>:<json>`` do payload (as que não são JSON são ignoradas)."""
    objetos: list[Any] = []
    for linha in rsc_texto(html).split("\n"):
        _, sep, resto = linha.partition(":")
        if not sep:
            continue
        try:
            objetos.append(json.loads(resto))
        except json.JSONDecodeError:
            continue
    return objetos


def _maior_ads(texto: str) -> list[Any]:
    melhor: list[Any] = []
    for m in re.finditer(r'"ads":\[', texto):
        try:
            obj, _ = _DECODER.raw_decode(texto, m.end() - 1)
        except json.JSONDecodeError:
            continue
        if isinstance(obj, list) and len(obj) > len(melhor):
            melhor = obj
    return melhor


def _inteiro(texto: str, chave: str) -> int | None:
    m = re.search(rf'"{re.escape(chave)}":(\d+)', texto)
    return int(m.group(1)) if m else None


@dataclass(frozen=True)
class PaginaBruta:
    """O que interessa de uma página capturada."""

    ads: list[Any]
    total: int | None
    tamanho: int | None
    indice: int | None
    categoria: str | None
    canonica: str | None = None
    #: ``expansionLoc`` (D121), só com ``CAMPOS_EXPANSAO``; nulo sem a chave.
    expansao: dict[str, Any] | None = None


def _expansao(texto: str) -> dict[str, Any] | None:
    m = re.search(r'"expansionLoc":\{', texto)
    if not m:
        return None
    try:
        obj, _ = _DECODER.raw_decode(texto, m.end() - 1)
    except json.JSONDecodeError:
        return None
    return {c: obj[c] for c in CAMPOS_EXPANSAO if c in obj} if isinstance(obj, dict) else None


def ler_pagina(html: str) -> PaginaBruta:
    texto = rsc_texto(html)
    cat = re.search(r'"selectedCategoryCode":"(\d+)"', texto)
    canonica = re.search(r'"canonicalUrl":"([^"]*)"', texto)
    return PaginaBruta(
        ads=_maior_ads(texto),
        total=_inteiro(texto, "totalOfAds"),
        tamanho=_inteiro(texto, "pageSize"),
        indice=_inteiro(texto, "pageIndex"),
        categoria=cat.group(1) if cat else None,
        canonica=canonica.group(1) if canonica else None,
        expansao=_expansao(texto),
    )


def id_real(item: Any) -> int | None:
    """``listId`` do item bruto como inteiro, ou None se for slot (sem ``listId``)."""
    if not isinstance(item, Mapping):
        return None
    bruto = item.get("listId")
    if bruto in (None, "", 0):
        return None
    try:
        return int(bruto)
    except (TypeError, ValueError):
        return None


# ----------------------------------------------------------------- redução

Tabela = dict[int, int]


def id_fixture(tabela: Tabela, real: int) -> int:
    """Id de fixture do ``listId`` real; atribui o próximo (pela ordem de chamada) se novo."""
    if real not in tabela:
        tabela[real] = ID_FIXTURE_INICIAL + len(tabela)
    return tabela[real]


def reescrever_url(url: str, subject: str, novo_id: int) -> str:
    """Troca host por ``*.fixture.invalid``, o slug pelo do título limpo e o id pelo novo."""
    partes = urlsplit(url)
    host = partes.hostname or ""
    sufixo = ".olx.com.br"
    sub = host[: -len(sufixo)] if host.endswith(sufixo) else ""
    sub = slugificar(sub) if sub else ""
    novo_host = f"{sub}.{DOMINIO_FIXTURE}" if sub else DOMINIO_FIXTURE
    segmentos = [slugificar(s) for s in partes.path.split("/") if s]
    pasta = [s for s in segmentos[:-1] if s]
    slug = slugificar(subject)
    ultimo = f"{slug}-{novo_id}" if slug else str(novo_id)
    return f"https://{novo_host}/" + "/".join([*pasta, ultimo])


def reescrever_canonica(url: str) -> str:
    """``canonicalUrl``: mantém caminho e consulta (D90 compara o caminho), troca o host."""
    partes = urlsplit(url)
    host = partes.hostname or ""
    sufixo = ".olx.com.br"
    sub = slugificar(host[: -len(sufixo)]) if host.endswith(sufixo) else ""
    novo_host = f"{sub}.{DOMINIO_FIXTURE}" if sub else DOMINIO_FIXTURE
    consulta = f"?{partes.query}" if partes.query else ""
    return f"https://{novo_host}{partes.path or '/'}{consulta}"


def _limpo(valor: Any, vendedor: str | None = None, construtora: str | None = None) -> Any:
    return (
        limpar_texto(valor, vendedor, construtora=construtora) if isinstance(valor, str) else valor
    )


def nome_do_vendedor(bruto: Mapping[str, Any]) -> str | None:
    """Nome do anunciante (``olxPay``), usado só para tirá-lo do texto livre; nunca é gravado."""
    olx_pay = bruto.get("olxPay")
    nome = olx_pay.get("transactionalSellerName") if isinstance(olx_pay, Mapping) else None
    return nome if isinstance(nome, str) else None


def nome_da_construtora(bruto: Mapping[str, Any]) -> str | None:
    """Valor de ``property_developer_name`` (D93), usado só para tirá-lo do texto livre."""
    nome = props_de(bruto).get(PROPRIEDADE_CONSTRUTORA)
    return nome if nome and nome != "None" else None


def _reduzir_propriedade(p: Mapping[str, Any]) -> dict[str, Any]:
    saida = {c: p[c] for c in CAMPOS_PROPRIEDADE if c in p}
    if p.get("name") == PROPRIEDADE_CONSTRUTORA and "value" in saida:
        saida["value"] = MARCADOR_CONSTRUTORA
    return saida


def reduzir_anuncio(bruto: Mapping[str, Any], novo_id: int) -> dict[str, Any]:
    """Item bruto -> item reduzido (só a lista de permissão, textos limpos, ids trocados)."""
    vendedor = nome_do_vendedor(bruto)
    construtora = nome_da_construtora(bruto)
    subject = _limpo(bruto.get("subject"), vendedor, construtora)
    saida: dict[str, Any] = {}
    for chave in CAMPOS_ITEM:
        if chave not in bruto:
            continue
        valor = bruto[chave]
        if chave == "listId":
            saida[chave] = novo_id
        elif chave == "url":
            ok = isinstance(valor, str) and isinstance(subject, str)
            saida[chave] = reescrever_url(valor, subject, novo_id) if ok else None
        elif chave in ("subject", "location"):
            saida[chave] = subject if chave == "subject" else _limpo(valor, vendedor, construtora)
        elif chave == "locationDetails":
            saida[chave] = (
                {
                    c: _limpo(valor[c], vendedor, construtora)
                    for c in CAMPOS_LOCALIZACAO
                    if c in valor
                }
                if isinstance(valor, Mapping)
                else None
            )
        elif chave == "properties":
            saida[chave] = [
                _reduzir_propriedade(p)
                for p in (valor if isinstance(valor, list) else [])
                if isinstance(p, Mapping) and p.get("name") in PROPRIEDADES_PERMITIDAS
            ]
        elif chave == "images":
            saida[chave] = _reduzir_imagens(valor, novo_id)
        else:
            saida[chave] = valor
    return saida


def _reduzir_imagens(valor: Any, novo_id: int) -> list[dict[str, str]]:
    if not isinstance(valor, list) or not valor or not isinstance(valor[0], Mapping):
        return []
    primeira = valor[0]
    marcador = {
        "original": f"https://{DOMINIO_IMAGENS}/{novo_id}.jpg",
        "originalWebp": f"https://{DOMINIO_IMAGENS}/{novo_id}.webp",
    }
    return [{c: marcador[c] for c in CAMPOS_IMAGEM if c in primeira}]


def reduzir_slot(numero: int, bruto: Mapping[str, Any]) -> dict[str, Any]:
    """Slot de publicidade: ``advertisingId`` vira marcador; nada mais é mantido."""
    saida: dict[str, Any] = {"advertisingId": f"fixture-slot-{numero}"}
    if "deviceType" in bruto:
        saida["deviceType"] = bruto["deviceType"]
    return saida


def montar_html(
    ads: Sequence[Mapping[str, Any]],
    *,
    total: int | None,
    tamanho: int | None,
    indice: int | None,
    categoria: str | None,
    canonica: str | None = None,
    expansao: Mapping[str, Any] | None = None,
) -> str:
    """HTML mínimo com o payload no formato ``self.__next_f.push([1,"<JSON escapado>"])``.

    ``canonica`` (já reescrita) só entra quando dada: o lote das PoCs não a leva. ``expansao``
    (D121) também só entra quando dada.
    """
    props: dict[str, Any] = {"ads": list(ads)}
    if indice is not None:
        props["pageIndex"] = indice
    if total is not None:
        props["totalOfAds"] = total
    if tamanho is not None:
        props["pageSize"] = tamanho
    props["topoVipSelection"] = {"seller": None, "ads": []}
    if categoria is not None:
        props["selectedCategoryCode"] = categoria
    props["pageType"] = "listing"
    if canonica is not None:
        props["canonicalUrl"] = canonica
    if expansao is not None:
        props["expansionLoc"] = {c: expansao[c] for c in CAMPOS_EXPANSAO if c in expansao}
    arvore = ["$", "main", None, {"children": ["$", "$L38", None, props]}]
    linha = "20:" + json.dumps(arvore, ensure_ascii=False, separators=(",", ":")) + "\n"
    # String JSON escapada, sem as aspas externas; "</" escapado para não fechar o <script>.
    literal = json.dumps(linha, ensure_ascii=False)[1:-1].replace("</", "<\\/")
    return (
        '<!DOCTYPE html>\n<html lang="pt-BR"><head><meta charset="utf-8">'
        "<title>Fixture anonimizada</title></head><body>"
        "<script>(self.__next_f=self.__next_f||[]).push([0])</script>"
        f'<script>self.__next_f.push([1,"{literal}"])</script>'
        "</body></html>\n"
    )


@dataclass
class ResultadoReducao:
    html: str
    meta: dict[str, Any]
    itens: int
    slots: int
    ids: list[int] = field(default_factory=list)


def _parametros_busca(url_captura: str | None) -> dict[str, Any] | None:
    if not url_captura:
        return None
    partes = urlsplit(url_captura)
    # Só caminho e consulta: sem host, cookies ou cabeçalhos.
    return {"caminho": partes.path, "consulta": dict(parse_qsl(partes.query))}


def montar_meta(
    *,
    caso: str,
    descricao: str,
    data_captura: str | None,
    itens: int,
    slots: int,
    total: int | None,
    tamanho: int | None,
    pagina: int | None,
    categoria: str | None,
    url_captura: str | None = None,
    entrada: str | None = None,
    entrada_sha256: str | None = None,
    sintetico: bool = False,
    extras: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    meta: dict[str, Any] = {
        "versao_redutor": VERSAO_REDUTOR,
        "caso": caso,
        "descricao": descricao,
        "sintetico": sintetico,
        "data_captura": data_captura,
        "entrada": entrada,
        "entrada_sha256": entrada_sha256,
        "categoria_id": categoria,
        "pagina": pagina,
        "parametros_busca": _parametros_busca(url_captura),
        "total_de_anuncios": total,
        "tamanho_pagina": tamanho,
        "itens": itens,
        "slots": slots,
    }
    if extras:
        meta.update(extras)
    return meta


def reduzir_html(
    html: str,
    tabela: Tabela,
    *,
    caso: str = "pagina",
    descricao: str = "",
    data_captura: str | None = None,
    entrada: str | None = None,
    url_captura: str | None = None,
    manter_canonica: bool = False,
) -> ResultadoReducao:
    """HTML bruto -> fixture reduzida (HTML + meta). ``tabela`` é atualizada com ids novos.

    Itens e slots mantêm a ordem original. Mesma entrada com a mesma tabela inicial gera a
    mesma saída, byte a byte. ``manter_canonica`` (D93) grava o ``canonicalUrl`` reescrito.
    """
    pagina = ler_pagina(html)
    saida: list[dict[str, Any]] = []
    ids: list[int] = []
    slots = 0
    for item in pagina.ads:
        real = id_real(item)
        if real is not None:
            novo = id_fixture(tabela, real)
            saida.append(reduzir_anuncio(item, novo))
            ids.append(novo)
        elif isinstance(item, Mapping) and "advertisingId" in item and slots < MAX_SLOTS:
            slots += 1
            saida.append(reduzir_slot(slots, item))
    pagina_html = montar_html(
        saida,
        total=pagina.total,
        tamanho=pagina.tamanho,
        indice=pagina.indice,
        categoria=pagina.categoria,
        canonica=(
            reescrever_canonica(pagina.canonica) if manter_canonica and pagina.canonica else None
        ),
        expansao=pagina.expansao,
    )
    meta = montar_meta(
        caso=caso,
        descricao=descricao,
        data_captura=data_captura,
        itens=len(ids),
        slots=slots,
        total=pagina.total,
        tamanho=pagina.tamanho,
        pagina=pagina.indice,
        categoria=pagina.categoria,
        url_captura=url_captura,
        entrada=entrada,
        entrada_sha256=hashlib.sha256(html.encode("utf-8")).hexdigest(),
    )
    return ResultadoReducao(html=pagina_html, meta=meta, itens=len(ids), slots=slots, ids=ids)


def serializar_meta(meta: Mapping[str, Any]) -> str:
    return json.dumps(meta, ensure_ascii=False, indent=2) + "\n"


def gravar_fixture(pasta: Path, html: str, meta: Mapping[str, Any]) -> None:
    pasta.mkdir(parents=True, exist_ok=True)
    # Bytes explícitos: o Windows não pode converter \n em \r\n (saída idêntica em qualquer SO).
    (pasta / "page.html").write_bytes(html.encode("utf-8"))
    (pasta / "page.meta.json").write_bytes(serializar_meta(meta).encode("utf-8"))


# ----------------------------------------------------------------- casos escolhidos de propósito

Bruto = Mapping[str, Any]


def props_de(item: Bruto) -> dict[str, str]:
    props = item.get("properties")
    if not isinstance(props, list):
        return {}
    return {str(p.get("name")): str(p.get("value")) for p in props if isinstance(p, Mapping)}


def _preco(item: Bruto) -> int:
    return int(re.sub(r"\D", "", str(item.get("priceValue") or "")) or 0)


def _categoria(item: Bruto) -> str:
    return str(item.get("listingCategoryId"))


def _escolher(
    pool: Sequence[Bruto],
    pred: Callable[[Bruto], bool],
    n: int,
    usados: set[int],
    categoria: str | None = None,
) -> list[Bruto]:
    """Primeiros ``n`` itens do ``pool`` (ordem de aparição) que satisfazem ``pred``."""
    achados: list[Bruto] = []
    for item in pool:
        real = id_real(item)
        if real is None or real in usados:
            continue
        if categoria is not None and _categoria(item) != categoria:
            continue
        if pred(item):
            achados.append(item)
            usados.add(real)
            if len(achados) == n:
                break
    return achados


@dataclass(frozen=True)
class Selecao:
    """Itens de um caso: ``positivos`` exibem o caso; ``contraste`` são o termo de comparação."""

    positivos: list[Bruto]
    contraste: list[Bruto] = field(default_factory=list)
    #: Índices (na lista final) onde entram slots de publicidade.
    posicoes_slots: tuple[int, ...] = ()
    #: Campos alterados à mão (caso sintético); vazio nos casos reais.
    ajustes: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Caso:
    nome: str
    descricao: str
    selecionar: Callable[[Sequence[Bruto]], Selecao]
    sintetico: bool = False


def _sem(chave: str) -> Callable[[Bruto], bool]:
    return lambda i: chave not in props_de(i)


def _tem(chave: str, valor: str) -> Callable[[Bruto], bool]:
    return lambda i: props_de(i).get(chave) == valor


def _sel_sem_tipo(pool: Sequence[Bruto]) -> Selecao:
    u: set[int] = set()
    pos = _escolher(pool, _sem("real_estate_type"), 2, u, "1002")
    ctr = _escolher(pool, lambda i: "real_estate_type" in props_de(i), 4, u, "1002")
    return Selecao(pos, ctr)


def _sel_cond_zero(pool: Sequence[Bruto]) -> Selecao:
    u: set[int] = set()
    pos = _escolher(pool, _tem("condominio", "R$ 0"), 3, u, "1002")
    pos += _escolher(pool, _tem("condominio", "R$ 0"), 2, u, "1001")
    # Zero é diferente de ausente: um item sem a propriedade serve de contraste.
    ctr = _escolher(pool, _sem("condominio"), 1, u)
    return Selecao(pos, ctr)


def _sel_iptu_ausente(pool: Sequence[Bruto]) -> Selecao:
    u: set[int] = set()
    pos = _escolher(pool, _sem("iptu"), 3, u, "1002")
    pos += _escolher(pool, _sem("iptu"), 2, u, "1001")
    ctr = _escolher(pool, _tem("iptu", "R$ 0"), 1, u)
    return Selecao(pos, ctr)


def _sel_preco_anterior(pool: Sequence[Bruto]) -> Selecao:
    u: set[int] = set()
    pos = _escolher(pool, lambda i: bool(i.get("oldPrice")), 4, u, "1002")
    pos += _escolher(pool, lambda i: bool(i.get("oldPrice")), 4, u, "1001")
    return Selecao(pos)


def _ressuscitado(item: Bruto) -> bool:
    try:
        return int(str(item.get("lastBumpAgeSecs"))) > 0
    except ValueError:
        return False


def _sel_ressuscitado(pool: Sequence[Bruto]) -> Selecao:
    u: set[int] = set()
    pos = _escolher(pool, _ressuscitado, 3, u, "1002")
    pos += _escolher(pool, _ressuscitado, 3, u, "1001")
    ctr = _escolher(pool, lambda i: not _ressuscitado(i), 2, u)
    return Selecao(pos, ctr)


def _sel_destaque(pool: Sequence[Bruto]) -> Selecao:
    u: set[int] = set()
    pos = _escolher(pool, lambda i: bool(i.get("isFeatured")), 2, u)
    pos += _escolher(pool, lambda i: bool(i.get("hasRealEstateHighlight")), 3, u)
    ctr = _escolher(
        pool,
        lambda i: (
            not (i.get("isFeatured") or i.get("hasRealEstateHighlight") or i.get("fixedOnTop"))
        ),
        1,
        u,
    )
    return Selecao(pos, ctr)


def _sel_fixo_no_topo(pool: Sequence[Bruto]) -> Selecao:
    # Nenhum item real tem fixedOnTop verdadeiro: 2 itens reais ganham o campo à mão.
    u: set[int] = set()
    sel = _escolher(pool, lambda i: i.get("fixedOnTop") is False, 5, u)
    ids = [id_real(i) for i in sel[:2]]
    return Selecao(sel[:2], sel[2:], ajustes={"fixedOnTop": True, "_ids": ids})


def _duplo_proposito(item: Bruto) -> bool:
    texto = str(item.get("subject")).lower()
    return "venda" in texto and "alug" in texto


def _sel_finalidade(pool: Sequence[Bruto]) -> Selecao:
    # Títulos que citam venda E aluguel: só o listingCategoryId diz a finalidade (D32).
    u: set[int] = set()
    pos = _escolher(pool, _duplo_proposito, 3, u, "1001")
    pos += _escolher(pool, _duplo_proposito, 3, u, "1002")
    return Selecao(pos)


def _sel_valor_alto(pool: Sequence[Bruto]) -> Selecao:
    vendas = [i for i in pool if _categoria(i) == "1001" and id_real(i) is not None]
    return Selecao(sorted(vendas, key=lambda i: (-_preco(i), id_real(i) or 0))[:5])


def _sel_slots(pool: Sequence[Bruto]) -> Selecao:
    u: set[int] = set()
    pos = _escolher(pool, lambda _i: True, 5, u, "1002")
    return Selecao(pos, posicoes_slots=(2, 4))


CASOS: tuple[Caso, ...] = (
    Caso(
        "aluguel_sem_tipo_imovel",
        "Aluguel sem a propriedade real_estate_type (enum cai no padrão da spec).",
        _sel_sem_tipo,
    ),
    Caso(
        "condominio_zero",
        "Condomínio 'R$ 0' (zero legítimo) e um contraste com a propriedade ausente.",
        _sel_cond_zero,
    ),
    Caso(
        "iptu_ausente",
        "Sem a propriedade iptu (nulo, não zero); um contraste com 'R$ 0'.",
        _sel_iptu_ausente,
    ),
    Caso(
        "preco_anterior",
        "oldPrice preenchido (preço anterior), em aluguel e venda.",
        _sel_preco_anterior,
    ),
    Caso(
        "anuncio_ressuscitado",
        "lastBumpAgeSecs maior que zero (anúncio renovado); dois itens com 0 de contraste.",
        _sel_ressuscitado,
    ),
    Caso(
        "destaque",
        "isFeatured e hasRealEstateHighlight verdadeiros (fixedOnTop nunca é verdadeiro "
        "nos dados reais: veja destaque_fixo_no_topo).",
        _sel_destaque,
    ),
    Caso(
        "destaque_fixo_no_topo",
        "SINTÉTICO: 2 itens reais com fixedOnTop forçado para true (caso inexistente no real).",
        _sel_fixo_no_topo,
        sintetico=True,
    ),
    Caso(
        "finalidade_por_categoria",
        "Títulos que citam venda e aluguel: a finalidade vem só de listingCategoryId.",
        _sel_finalidade,
    ),
    Caso("venda_valor_alto", "Os 5 maiores valores de venda do lote.", _sel_valor_alto),
    Caso(
        "slot_sem_listid",
        "5 itens com 2 slots de publicidade (sem listId) entre eles: devem ser descartados.",
        _sel_slots,
    ),
)


def montar_caso(
    caso: Caso, pool: Sequence[Bruto], tabela: Tabela, data_captura: str
) -> ResultadoReducao:
    """Fixture de caso: itens reais escolhidos, reduzidos com a mesma tabela do lote."""
    sel = caso.selecionar(pool)
    brutos = [dict(i) for i in sel.positivos + sel.contraste]
    ids_alterados: list[int] = []
    campos_sinteticos: list[str] = []
    if caso.sintetico:
        reais_alterados = sel.ajustes["_ids"]
        for item in brutos:
            if id_real(item) in reais_alterados:
                item["fixedOnTop"] = True
        campos_sinteticos = ["fixedOnTop"]
    itens: list[dict[str, Any]] = []
    for item in brutos:
        real = id_real(item)
        if real is None:
            continue
        itens.append(reduzir_anuncio(item, id_fixture(tabela, real)))
    n_pos = len(sel.positivos)
    ids_caso = [i["listId"] for i in itens[:n_pos]]
    ids_contraste = [i["listId"] for i in itens[n_pos:]]
    if caso.sintetico:
        ids_alterados = ids_caso
    slots = 0
    for pos in sel.posicoes_slots:
        slots += 1
        itens.insert(pos, reduzir_slot(slots, {"deviceType": "desktop"}))
    categorias = {str(i.get("listingCategoryId")) for i in itens if "listId" in i}
    categoria = categorias.pop() if len(categorias) == 1 else None
    n_itens = sum(1 for i in itens if "listId" in i)
    html = montar_html(itens, total=n_itens, tamanho=50, indice=1, categoria=categoria)
    extras: dict[str, Any] = {
        "origem": "itens reais escolhidos de propósito entre as páginas capturadas do lote",
        "total_de_anuncios_ajustado": True,
        "ids_do_caso": ids_caso,
        "ids_de_contraste": ids_contraste,
    }
    if caso.sintetico:
        extras["campos_sinteticos"] = campos_sinteticos
        extras["ids_sinteticos"] = ids_alterados
    meta = montar_meta(
        caso=caso.nome,
        descricao=caso.descricao,
        data_captura=data_captura,
        itens=n_itens,
        slots=slots,
        total=n_itens,
        tamanho=50,
        pagina=1,
        categoria=categoria,
        sintetico=caso.sintetico,
        extras=extras,
    )
    return ResultadoReducao(html=html, meta=meta, itens=n_itens, slots=slots, ids=ids_caso)


# ----------------------------------------------------------------- lote (regerar tudo)

DATA_CAPTURA_LOTE = "2026-12-03"


@dataclass(frozen=True)
class Entrada:
    """Uma captura bruta do lote. ``saida`` vazio = só entra na tabela de ids e no conjunto."""

    arquivo: str  # relativo a docs/plano
    relatorio: str  # report.json que a descreve (relativo a docs/plano)
    caso_relatorio: str  # valor de "case" no report.json
    saida: str = ""
    descricao: str = ""
    duplicata_de: str = ""


LOTE: tuple[Entrada, ...] = (
    Entrada(
        "poc1/fixtures/A_path_chrome.html",
        "poc1/fixtures/report.json",
        "A_path_chrome",
        "aluguel_pagina_completa",
        "Página 1 de aluguel (SP e região): 50 itens e 7 slots de publicidade.",
    ),
    Entrada(
        "poc1/fixtures/B_path_chrome110.html",
        "poc1/fixtures/report.json",
        "B_path_chrome110",
        duplicata_de="poc1/fixtures/A_path_chrome.html",
    ),
    Entrada("poc1/fixtures/C_query_precos.html", "poc1/fixtures/report.json", "C_query_precos"),
    Entrada("poc1/fixtures/D_query_pagina2.html", "poc1/fixtures/report.json", "D_query_pagina2"),
    Entrada(
        "poc3/fixtures/aluguel_apartamentos.html",
        "poc3/fixtures/report.json",
        "aluguel_apartamentos",
    ),
    Entrada(
        "poc3/fixtures/venda_geral.html",
        "poc3/fixtures/report.json",
        "venda_geral",
        "venda_pagina_completa",
        "Página 1 de venda (SP e região): 50 itens e 7 slots de publicidade.",
    ),
    Entrada(
        "poc3/fixtures/venda_terrenos.html",
        "poc3/fixtures/report.json",
        "venda_terrenos",
        duplicata_de="poc3/fixtures/venda_geral.html",
    ),
    Entrada(
        "poc3/fixtures/venda_apartamentos.html",
        "poc3/fixtures/report.json",
        "venda_apartamentos",
    ),
    Entrada("poc3/fixtures/venda_casas.html", "poc3/fixtures/report.json", "venda_casas"),
)


def _url_do_relatorio(raiz_docs: Path, entrada: Entrada) -> str | None:
    dados = json.loads((raiz_docs / entrada.relatorio).read_text(encoding="utf-8"))
    for linha in dados:
        if linha.get("case") == entrada.caso_relatorio:
            return str(linha.get("url"))
    return None


def regerar(raiz_docs: Path, pasta_saida: Path, pasta_raw: Path) -> int:
    """Regera todas as fixtures a partir dos HTML brutos. Devolve o código de saída."""
    tabela: Tabela = {}
    pool: list[Bruto] = []
    vistos: set[int] = set()
    ids_por_entrada: dict[str, list[int]] = {}
    erros = 0
    for entrada in LOTE:
        caminho = raiz_docs / entrada.arquivo
        html = caminho.read_text(encoding="utf-8")
        pagina = ler_pagina(html)
        ids_reais = [r for r in (id_real(i) for i in pagina.ads) if r is not None]
        ids_por_entrada[entrada.arquivo] = ids_reais
        if entrada.duplicata_de:
            igual = ids_por_entrada.get(entrada.duplicata_de) == ids_reais
            log.info(
                "%s: duplicata de %s (mesmos ids e ordem: %s); ignorada",
                entrada.arquivo,
                entrada.duplicata_de,
                igual,
            )
            if not igual:
                erros += 1
            continue
        for item in pagina.ads:
            real = id_real(item)
            if real is not None and real not in vistos:
                vistos.add(real)
                pool.append(item)
        resultado = reduzir_html(
            html,
            tabela,
            caso=entrada.saida or entrada.caso_relatorio,
            descricao=entrada.descricao,
            data_captura=DATA_CAPTURA_LOTE,
            entrada=caminho.name,
            url_captura=_url_do_relatorio(raiz_docs, entrada),
        )
        log.info(
            "%s: %d itens, %d slots, totalOfAds=%s, pageSize=%s, pagina=%s",
            entrada.arquivo,
            resultado.itens,
            resultado.slots,
            resultado.meta["total_de_anuncios"],
            resultado.meta["tamanho_pagina"],
            resultado.meta["pagina"],
        )
        if entrada.saida:
            gravar_fixture(pasta_saida / entrada.saida, resultado.html, resultado.meta)
    for caso in CASOS:
        resultado = montar_caso(caso, pool, tabela, DATA_CAPTURA_LOTE)
        log.info("caso %s: %d itens, %d slots", caso.nome, resultado.itens, resultado.slots)
        gravar_fixture(pasta_saida / caso.nome, resultado.html, resultado.meta)
    # D93: o lote ao vivo vem DEPOIS, continuando a tabela (o primeiro lote não muda).
    erros += regerar_ao_vivo(pasta_raw / PASTA_AO_VIVO, pasta_saida, tabela)
    # D121: o lote de 2026-12-12 (nível cidade) vem por último, continuando a tabela.
    erros += regerar_cidade(pasta_raw / PASTA_CIDADE, pasta_saida, tabela)
    gravar_tabela(pasta_raw / "tabela_ids.json", tabela)
    log.info("tabela real->fixture: %d ids em %s", len(tabela), pasta_raw / "tabela_ids.json")
    return 1 if erros else 0


# ----------------------------------------------------------------- lote ao vivo (D93)

DATA_CAPTURA_AO_VIVO = "2026-12-10"
#: Pasta do lote dentro de ``fixtures/raw/`` (fora do git).
PASTA_AO_VIVO = "live-2026-12-10"
#: Seção da ficha da fonte que descreve cada página do lote.
FICHA_AO_VIVO = "docs/fontes/olx-imoveis.md, seção 'Verificação de 2026-12-10'"


@dataclass(frozen=True)
class EntradaAoVivo:
    """Uma página do lote ao vivo. ``saida`` vazio = só entra na tabela de ids."""

    arquivo: str  # relativo a fixtures/raw/live-2026-12-10
    saida: str = ""
    descricao: str = ""
    exercita: tuple[str, ...] = ()


#: Na ordem da captura (a mesma dos ``run*.err``): define a ordem dos ids novos.
LOTE_AO_VIVO: tuple[EntradaAoVivo, ...] = (
    EntradaAoVivo(
        "run1/pagina-001.html",
        "lancamento_injetado_aluguel",
        "Página 1 de aluguel de apartamentos (SP) com os 7 lançamentos injetados "
        "(property_developer_name, categoria 1002, tipo 'Venda - ...', preço de venda).",
        (
            "D87: exclude lancamento_injetado (property_developer_name) nos ids_injetados",
            "D88: finalidade_conflitante (categoria 1002 contra o prefixo 'Venda')",
            "D89: os mesmos ids nas mesmas posições de toda listagem",
            "D90: contraste, canonicalUrl coerente com o caminho pedido",
            "D91: contraste, pageIndex igual à página pedida",
        ),
    ),
    EntradaAoVivo("run2/pagina-001.html"),
    EntradaAoVivo("run2/pagina-002.html"),
    EntradaAoVivo("run3/pagina-001.html"),
    EntradaAoVivo(
        "run3/pagina-002.html",
        "terrenos_pagina_completa",
        "Página 1 de terrenos (SP, categoria 1100): 43 itens 'Terrenos' e os 7 lançamentos "
        "injetados (apartamentos com a categoria da página).",
        (
            "D92: categoria 1100 é venda (terreno)",
            "D88: tipo_conflitante (apartamento na categoria de terrenos) nos ids_injetados",
            "D87: exclude lancamento_injetado nos ids_injetados",
        ),
    ),
    EntradaAoVivo(
        "run3/pagina-003.html",
        "comercio_pagina_completa",
        "Página 1 de comércio e indústria (SP, categoria 1120): 43 itens sem real_estate_type "
        "e os 7 lançamentos injetados (os únicos com tipo).",
        (
            "D92: categoria 1120 continua sem mapeamento de finalidade (fica de fora)",
            "D87: exclude lancamento_injetado nos ids_injetados",
        ),
    ),
    EntradaAoVivo(
        "run3/pagina-004.html",
        "teto_de_pagina",
        "Pedido ?o=101 servido com pageIndex 100: a OLX limita à página 100 sem avisar.",
        (
            "D91: pageIndex devolvido (100) difere do pedido (101): a busca para sem "
            "aproveitar a página, aviso pagina_diferente_da_pedida",
            "D87: exclude lancamento_injetado nos ids_injetados",
        ),
    ),
    EntradaAoVivo("run3/pagina-005.html"),
    EntradaAoVivo(
        "run3/pagina-006.html",
        "fallback_slug_inexistente",
        "Slug de cidade inventado servido com 200 e canonicalUrl /imoveis/aluguel "
        "(Brasil inteiro, 581602 anúncios): fallback silencioso.",
        (
            "D90: caminho canônico não é prefixo coerente do pedido: unexpected_redirect, "
            "a página nunca vira resultado",
            "D87: exclude lancamento_injetado nos ids_injetados",
        ),
    ),
)

_DEBUG_HTML = re.compile(r"--debug-html: (\S+) gravada em (.+)$")


def urls_do_lote_ao_vivo(pasta: Path) -> dict[str, str]:
    """``runN/pagina-XXX.html`` -> URL pedida, lida das linhas ``--debug-html`` dos ``.err``."""
    urls: dict[str, str] = {}
    for err in sorted(pasta.glob("run*.err")):
        for linha in err.read_text(encoding="utf-8").splitlines():
            try:
                registro = json.loads(linha)
            except json.JSONDecodeError:
                continue
            m = _DEBUG_HTML.match(str(registro.get("mensagem", "")))
            if m:
                partes = re.split(r"[\\/]", m.group(2).strip())
                urls["/".join(partes[-2:])] = m.group(1)
    return urls


def _extras_ao_vivo(
    entrada: EntradaAoVivo, pagina: PaginaBruta, tabela: Tabela, url: str | None
) -> dict[str, Any]:
    itens = [i for i in pagina.ads if id_real(i) is not None]
    injetados = [
        (n, tabela[id_real(i) or 0])
        for n, i in enumerate(itens)
        if PROPRIEDADE_CONSTRUTORA in props_de(i)
    ]
    consulta = dict(parse_qsl(urlsplit(url).query)) if url else {}
    return {
        "origem": f"página inteira capturada ao vivo ({FICHA_AO_VIVO})",
        "pagina_pedida": int(consulta.get("o", "1")),
        "caminho_canonico": urlsplit(pagina.canonica).path if pagina.canonica else None,
        "exercita": list(entrada.exercita),
        "ids_injetados": [novo for _, novo in injetados],
        "posicoes_injetados": [n for n, _ in injetados],
    }


def regerar_ao_vivo(pasta: Path, pasta_saida: Path, tabela: Tabela) -> int:
    """Lote de 2026-12-10 (D93), continuando ``tabela``. Devolve o número de erros."""
    if not pasta.is_dir():
        log.error("%s não existe: fixtures do lote ao vivo não regeradas", pasta)
        return 1
    urls = urls_do_lote_ao_vivo(pasta)
    erros = 0
    for entrada in LOTE_AO_VIVO:
        html = (pasta / entrada.arquivo).read_text(encoding="utf-8")
        url = urls.get(entrada.arquivo)
        if url is None:
            log.error("%s: URL pedida não achada nos .err", entrada.arquivo)
            erros += 1
        resultado = reduzir_html(
            html,
            tabela,
            caso=entrada.saida or entrada.arquivo,
            descricao=entrada.descricao,
            data_captura=DATA_CAPTURA_AO_VIVO,
            entrada=f"{PASTA_AO_VIVO}/{entrada.arquivo}",
            url_captura=url,
            manter_canonica=True,
        )
        resultado.meta.update(_extras_ao_vivo(entrada, ler_pagina(html), tabela, url))
        log.info(
            "%s: %d itens, %d slots, pageIndex=%s, injetados=%d",
            entrada.arquivo,
            resultado.itens,
            resultado.slots,
            resultado.meta["pagina"],
            len(resultado.meta["ids_injetados"]),
        )
        if entrada.saida:
            gravar_fixture(pasta_saida / entrada.saida, resultado.html, resultado.meta)
    return erros


# ----------------------------------------------------------------- lote por cidade (D121)

DATA_CAPTURA_CIDADE = "2026-12-12"
#: Pasta do lote dentro de ``fixtures/raw/`` (fora do git).
PASTA_CIDADE = "live-2026-12-12-cidade"
#: Seção da ficha da fonte que descreve cada página do lote.
FICHA_CIDADE = "docs/fontes/olx-imoveis.md, seção 'Verificação de 2026-12-12'"


@dataclass(frozen=True)
class EntradaCidade:
    """Uma página do lote por cidade: ``caso`` é o número da linha em ``relatorio.jsonl``.
    ``saida`` vazio = só entra na tabela de ids."""

    arquivo: str  # relativo a fixtures/raw/live-2026-12-12-cidade
    caso: int
    saida: str = ""
    descricao: str = ""
    exercita: tuple[str, ...] = ()


#: Na ordem da captura: define a ordem dos ids novos. A 6ª (308, sem payload) fica de fora.
LOTE_CIDADE: tuple[EntradaCidade, ...] = (
    EntradaCidade("01_guarulhos_casas.html", 1),
    EntradaCidade(
        "02_sao_bento_casas.html",
        2,
        "cidade_sem_expansao",
        "Página 1 de casas à venda de uma cidade pequena (SP, totalOfAds 105): 50 itens, todos "
        "da cidade pedida, sem expansionLoc.",
        (
            "D121 item 1: caminho /{finalidade}/{tipo}/estado-{uf}/{cidade} respeitado",
            "D121 item 3: contraste, sem a marca de expansão a paginação segue",
            "D90: contraste, canonicalUrl igual ao caminho pedido",
        ),
    ),
    EntradaCidade("03_sto_antonio_terrenos.html", 3),
    EntradaCidade(
        "04_paraisopolis_casas.html",
        4,
        "cidade_com_expansao",
        "Página 1 de casas à venda de uma cidade pequena (MG) com expansionLoc (index 22): 22 "
        "itens da cidade pedida e depois 28 de cidades próximas; totalOfAds do conjunto "
        "expandido.",
        (
            "D121 item 3: a página com expansionLoc é a última da busca",
            "D121 item 1, D120 item 2: os itens depois do índice da expansão são de outras "
            "cidades e saem pelo filtro de cidade (cidade_diferente)",
        ),
    ),
    EntradaCidade("05_sapucai_mirim_terrenos.html", 5),
)


def urls_do_lote_cidade(pasta: Path) -> dict[int, str]:
    """Número do caso -> URL pedida, lidos de ``relatorio.jsonl``."""
    urls: dict[int, str] = {}
    for linha in (pasta / "relatorio.jsonl").read_text(encoding="utf-8").splitlines():
        if linha.strip():
            registro = json.loads(linha)
            urls[int(registro["caso"])] = str(registro["url"])
    return urls


def _extras_cidade(
    entrada: EntradaCidade, pagina: PaginaBruta, tabela: Tabela, url: str | None
) -> dict[str, Any]:
    itens = [i for i in pagina.ads if id_real(i) is not None]
    consulta = dict(parse_qsl(urlsplit(url).query)) if url else {}
    municipios = [str((i.get("locationDetails") or {}).get("municipality") or "") for i in itens]
    indice = pagina.expansao.get("index") if pagina.expansao else None
    return {
        "origem": f"página inteira capturada ao vivo ({FICHA_CIDADE})",
        "pagina_pedida": int(consulta.get("o", "1")),
        "caminho_canonico": urlsplit(pagina.canonica).path if pagina.canonica else None,
        "exercita": list(entrada.exercita),
        "indice_expansao": indice,
        "itens_da_cidade_pedida": sum(1 for m in municipios if municipios and m == municipios[0]),
        "ids_injetados": [
            tabela[id_real(i) or 0] for i in itens if PROPRIEDADE_CONSTRUTORA in props_de(i)
        ],
    }


def regerar_cidade(pasta: Path, pasta_saida: Path, tabela: Tabela) -> int:
    """Lote de 2026-12-12 (D121), continuando ``tabela``. Devolve o número de erros."""
    if not pasta.is_dir():
        log.error("%s não existe: fixtures do lote por cidade não regeradas", pasta)
        return 1
    urls = urls_do_lote_cidade(pasta)
    erros = 0
    for entrada in LOTE_CIDADE:
        html = (pasta / entrada.arquivo).read_text(encoding="utf-8")
        url = urls.get(entrada.caso)
        if url is None:
            log.error("%s: URL pedida não achada no relatorio.jsonl", entrada.arquivo)
            erros += 1
        resultado = reduzir_html(
            html,
            tabela,
            caso=entrada.saida or entrada.arquivo,
            descricao=entrada.descricao,
            data_captura=DATA_CAPTURA_CIDADE,
            entrada=f"{PASTA_CIDADE}/{entrada.arquivo}",
            url_captura=url,
            manter_canonica=True,
        )
        resultado.meta.update(_extras_cidade(entrada, ler_pagina(html), tabela, url))
        log.info(
            "%s: %d itens, %d slots, expansionLoc=%s",
            entrada.arquivo,
            resultado.itens,
            resultado.slots,
            resultado.meta["indice_expansao"],
        )
        if entrada.saida:
            gravar_fixture(pasta_saida / entrada.saida, resultado.html, resultado.meta)
    return erros


def gravar_tabela(caminho: Path, tabela: Tabela) -> None:
    """Grava a tabela real -> fixture (FORA do git: vive em ``fixtures/raw/``)."""
    caminho.parent.mkdir(parents=True, exist_ok=True)
    dados = {
        "versao_redutor": VERSAO_REDUTOR,
        "tabela": {str(real): novo for real, novo in tabela.items()},
    }
    texto = json.dumps(dados, ensure_ascii=False, indent=1) + "\n"
    caminho.write_bytes(texto.encode("utf-8"))


def ler_tabela(caminho: Path) -> Tabela:
    if not caminho.exists():
        return {}
    dados = json.loads(caminho.read_text(encoding="utf-8"))
    return {int(real): int(novo) for real, novo in dados["tabela"].items()}


# ----------------------------------------------------------------- CLI


def _raiz_repo() -> Path:
    return Path(__file__).resolve().parent.parent


def _cmd_reduzir(args: argparse.Namespace) -> int:
    entrada = Path(args.entrada)
    html = entrada.read_text(encoding="utf-8")
    tabela_caminho = Path(args.tabela)
    tabela = ler_tabela(tabela_caminho)
    resultado = reduzir_html(
        html,
        tabela,
        caso=args.caso or entrada.stem,
        data_captura=args.data_captura,
        entrada=entrada.name,
        url_captura=args.url_captura,
    )
    gravar_fixture(Path(args.saida), resultado.html, resultado.meta)
    gravar_tabela(tabela_caminho, tabela)
    sys.stdout.write(f"{resultado.itens} itens, {resultado.slots} slots -> {args.saida}\n")
    return 0


def _cmd_regerar(args: argparse.Namespace) -> int:
    raiz = _raiz_repo()
    return regerar(Path(args.docs or raiz / "docs" / "plano"), Path(args.saida), Path(args.raw))


def _argumentos(argv: Sequence[str] | None) -> argparse.Namespace:
    raiz = _raiz_repo()
    base = raiz / "verticals" / "imoveis" / "tests" / "fixtures"
    ap = argparse.ArgumentParser(description="Reduz e anonimiza fixtures HTML da OLX (D41).")
    sub = ap.add_subparsers(dest="comando", required=True)

    uma = sub.add_parser("reduzir", help="reduz um HTML bruto (a tabela de ids é atualizada)")
    uma.add_argument("entrada", help="HTML bruto")
    uma.add_argument("--saida", required=True, help="pasta de saída (page.html e page.meta.json)")
    uma.add_argument("--tabela", required=True, help="JSON da tabela real->fixture (fora do git)")
    uma.add_argument("--caso", help="nome do caso (padrão: nome do arquivo)")
    uma.add_argument("--data-captura", help="AAAA-MM-DD da captura")
    uma.add_argument("--url-captura", help="URL pedida (só caminho e consulta vão para o meta)")
    uma.set_defaults(funcao=_cmd_reduzir)

    todas = sub.add_parser(
        "regerar", help="regera as fixtures dos dois lotes (PoCs em docs/ e ao vivo em raw/)"
    )
    todas.add_argument("--docs", help="pasta docs/plano (padrão: a do repositório)")
    todas.add_argument("--saida", default=str(base / "olx"))
    todas.add_argument("--raw", default=str(base / "raw"), help="tabela de ids (ignorada pelo git)")
    todas.set_defaults(funcao=_cmd_regerar)
    return ap.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s", stream=sys.stderr)
    args = _argumentos(argv)
    codigo: int = args.funcao(args)
    return codigo


def percorrer_strings(obj: Any, caminho: str = "$") -> Iterator[tuple[str, str]]:
    """Todas as strings de uma árvore JSON, com o caminho (``$.a[0].b``) de cada uma."""
    if isinstance(obj, str):
        yield caminho, obj
    elif isinstance(obj, Mapping):
        for k, v in obj.items():
            yield from percorrer_strings(v, f"{caminho}.{k}")
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from percorrer_strings(v, f"{caminho}[{i}]")


if __name__ == "__main__":
    raise SystemExit(main())
