"""Pipeline com FakeFetcher e relógio fixo, JSONL estável e a vertical de brinquedo."""

import ast
import json
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from scraper_engine import FakeFetcher, Pipeline, SpecError, load_spec
from scraper_engine.output import dumps_line, write_jsonl
from scraper_engine.spec import parse_spec

TOY = Path(__file__).parent / "fixtures" / "toy"
SRC = Path(__file__).parents[1] / "src" / "scraper_engine"
AGORA = datetime(2026, 12, 6, 12, 0, 0, tzinfo=UTC)
AGORA_ISO = "2026-12-06T12:00:00Z"
P1, P2 = "https://livraria.example/livros?p=1", "https://livraria.example/livros?p=2"


def html_rsc(payload: Any) -> str:
    """HTML mínimo com um push RSC contendo ``payload``."""
    return f"<script>self.__next_f.push([1,{json.dumps(json.dumps(payload))}])</script>"


def relogio() -> datetime:
    return AGORA


def _pipeline(fetcher: FakeFetcher) -> Pipeline:
    return Pipeline(load_spec(TOY / "livros.yaml"), fetcher, relogio)


def _fake() -> FakeFetcher:
    return FakeFetcher({P1: TOY / "pagina_1.html", P2: (TOY / "pagina_2.html").read_text("utf-8")})


async def test_vertical_de_brinquedo_ponta_a_ponta() -> None:
    res = await _pipeline(_fake()).run([P1, P2])
    assert res.ok
    assert res.n_paginas == 2
    assert res.status_http == {P1: 200, P2: 200}
    assert res.itens_brutos == 4
    assert res.descartados_por_motivo == {"sem:bookId": 1}
    assert res.erros_normalizacao == {"publicado_em": 1}
    assert res.enum_default_por_campo == {"formato": 1}
    assert (res.total_anunciado, res.page_size) == (3, 2)
    assert res.itens == [
        {
            "fonte": "livraria-exemplo",
            "vertical": "livros",
            "id": "101",
            "titulo": "O Guia [Edição 2]",
            "preco": 4990,
            "paginas": 208,
            "autor": "Douglas Adams",
            "capa": "https://img.example/101.jpg",
            "publicado_em": "2023-11-14T22:13:20Z",
            "atributos": {
                "isbn": "978-85",
                "formato": "capa_dura",
                "formato_bruto": "Capa DURA",
                "peso_g": 350,
            },
            "coletado_em": AGORA_ISO,
        },
        {
            "fonte": "livraria-exemplo",
            "vertical": "livros",
            "id": "102",
            "titulo": "Dom Casmurro",
            "preco": 123400,
            "paginas": 256,
            "autor": "Machado de Assis",
            "capa": None,
            "publicado_em": None,
            "atributos": {"formato": "outro", "formato_bruto": "Edição especial"},
            "coletado_em": AGORA_ISO,
        },
        {
            "fonte": "livraria-exemplo",
            "vertical": "livros",
            "id": "103",
            "titulo": "Livro de Bolso",
            "preco": 900001,
            "paginas": 90,
            "autor": "Autora Exemplo",
            "capa": None,
            "publicado_em": "2023-11-15T22:13:20Z",
            "atributos": {"formato": "brochura", "formato_bruto": "Brochura"},
            "coletado_em": AGORA_ISO,
        },
    ]


async def test_aceita_url_unica_como_texto() -> None:
    fake = _fake()
    res = await _pipeline(fake).run(P1)
    assert fake.calls == [P1]
    assert len(res.itens) == 2


async def test_status_diferente_de_200_vira_erro_explicito() -> None:
    fake = FakeFetcher({P1: "x", P2: TOY / "pagina_2.html"}, statuses={P1: 403})
    res = await _pipeline(fake).run([P1, P2])
    assert not res.ok
    assert res.erros == [f"{P1}: HTTP 403"]
    assert res.status_http == {P1: 403, P2: 200}
    assert res.paginas[0].erro == "HTTP 403"
    assert len(res.itens) == 1  # a página seguinte ainda é processada


async def test_url_desconhecida_e_404() -> None:
    res = await _pipeline(FakeFetcher({})).run([P1])
    assert res.erros == [f"{P1}: HTTP 404"]
    assert res.itens == []


async def test_pagina_sem_payload_vira_erro_de_extracao() -> None:
    res = await _pipeline(FakeFetcher({P1: "<html></html>"})).run([P1])
    assert not res.ok
    assert "extração" in res.erros[0]
    assert res.itens == []


async def test_atraso_simulado_usa_sleep_injetado() -> None:
    dormidos: list[float] = []

    async def sleep(s: float) -> None:
        dormidos.append(s)

    fake = FakeFetcher({P2: TOY / "pagina_2.html"}, delay=1.5, sleep=sleep)
    await _pipeline(fake).run([P2])
    assert dormidos == [1.5]


async def test_relogio_com_fuso_e_convertido_para_utc() -> None:
    from datetime import timedelta, timezone

    tz = timezone(timedelta(hours=-3))
    p = Pipeline(
        load_spec(TOY / "livros.yaml"), _fake(), lambda: datetime(2026, 12, 6, 9, 0, tzinfo=tz)
    )
    res = await p.run(P2)
    assert res.itens[0]["coletado_em"] == AGORA_ISO


def test_normalizador_desconhecido_na_spec_falha_na_criacao() -> None:
    spec = parse_spec(
        {
            "source": "s",
            "vertical": "v",
            "extract": {"type": "rsc_json", "items_key": "i"},
            "fields": {"a": {"path": "a", "parse": ["inexistente"]}},
        }
    )
    with pytest.raises(SpecError, match="inexistente"):
        Pipeline(spec, FakeFetcher({}), relogio)


async def test_spec_sem_atributos_nao_emite_chave_atributos() -> None:
    spec = parse_spec(
        {
            "source": "s",
            "vertical": "v",
            "extract": {"type": "rsc_json", "items_key": "i"},
            "fields": {"a": {"path": "a"}},
        }
    )
    html = html_rsc({"i": [{"a": 1}]})
    res = await Pipeline(spec, FakeFetcher({"u": html}), relogio).run("u")
    assert res.itens == [
        {"fonte": "s", "vertical": "v", "a": 1, "coletado_em": AGORA_ISO},
    ]


async def test_jsonl_estavel(tmp_path: Path) -> None:
    res = await _pipeline(_fake()).run([P1, P2])
    destino = tmp_path / "saida.jsonl"
    assert write_jsonl(res.itens, destino) == 3
    bruto = destino.read_bytes()
    assert b"\r" not in bruto
    assert bruto.endswith(b"\n")
    linhas = bruto.decode("utf-8").split("\n")
    assert linhas[-1] == ""
    assert "Edição" in linhas[0]  # sem escape de não-ASCII
    assert ", " not in linhas[0].split('"titulo"')[0]  # separadores compactos
    primeira = linhas[0]
    assert primeira.startswith('{"fonte":"livraria-exemplo","vertical":"livros","id":"101",')
    assert primeira.endswith(f'"coletado_em":"{AGORA_ISO}"}}')
    # segunda gravação é idêntica byte a byte
    outro = tmp_path / "outra.jsonl"
    write_jsonl(res.itens, outro)
    assert outro.read_bytes() == bruto


def test_dumps_line_preserva_ordem_de_insercao() -> None:
    item: dict[str, Any] = {"z": 1, "a": "é", "m": [1, 2]}
    assert dumps_line(item) == '{"z":1,"a":"é","m":[1,2]}'


TERMOS_PROIBIDOS = [
    "imovel",
    "imoveis",
    "imóvel",
    "imóveis",
    "aluguel",
    "olx",
    "condominio",
    "condomínio",
    "iptu",
    "venda",
    "apartamento",
]


def test_engine_src_nao_conhece_imoveis_nem_olx() -> None:
    padrao = re.compile("|".join(TERMOS_PROIBIDOS), re.IGNORECASE)
    achados = [
        f"{arq.relative_to(SRC)}:{n}: {linha.strip()}"
        for arq in SRC.rglob("*.py")
        for n, linha in enumerate(arq.read_text(encoding="utf-8").splitlines(), 1)
        if padrao.search(linha)
    ]
    assert achados == []


def test_engine_src_so_importa_dependencias_permitidas() -> None:
    permitidos = {"pydantic", "yaml", "curl_cffi", "scraper_engine"}  # D47 + curl_cffi (S5a)
    stdlib = __import__("sys").stdlib_module_names
    for arq in SRC.rglob("*.py"):
        for no in ast.walk(ast.parse(arq.read_text(encoding="utf-8"))):
            nomes: list[str] = []
            if isinstance(no, ast.Import):
                nomes = [a.name for a in no.names]
            elif isinstance(no, ast.ImportFrom) and no.level == 0 and no.module:
                nomes = [no.module]
            for n in nomes:
                topo = n.split(".")[0]
                assert topo in stdlib or topo in permitidos, f"{arq.name}: import {n}"
