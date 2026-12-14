"""Montagem das URLs de busca a partir dos parâmetros validados (D78, D80, D81).

O bloco ``search`` da spec diz como cada parâmetro vira trecho de caminho ou parâmetro de
consulta; o engine não conhece o significado de nenhum deles. Exemplo genérico::

    base_url: https://loja.example
    search:
      path: ["{secao}", "{formatos}", "regiao-{regiao}"]
      maps:
        secao: { livros: catalogo/livros, revistas: catalogo/revistas }
        formatos: { brochura: brochura, capa_dura: capa-dura }
      expand: formatos              # uma busca por formato pedido
      query:
        pmin: { param: preco_min_cent, convert: cents_to_units_floor }
        pmax: { param: preco_max_cent, convert: cents_to_units_ceil }
    pagination: { param: p, start: 1, max_pages: 3 }

Com ``{"secao": "livros", "formatos": ["brochura"], "regiao": "sul", "preco_max_cent": 4990}``
sai uma busca ``https://loja.example/catalogo/livros/brochura/regiao-sul?pmax=50``; a página 2
é a mesma URL com ``&p=2``.

Um valor do parâmetro de ``expand`` pode ter caminho próprio (D94), com os mesmos marcadores,
``maps`` e conversões; os demais valores seguem ``path``::

    search:
      path: ["{secao}", "{formatos}", "regiao-{regiao}"]
      expand: formatos
      expand_paths:
        formatos:
          digital: ["ebooks", "regiao-{regiao}"]

Com ``"formatos": ["brochura", "digital"]`` saem duas buscas: ``.../catalogo/livros/brochura/
regiao-sul`` e ``.../ebooks/regiao-sul`` (``digital`` não precisa de entrada em ``maps``, porque
o caminho dele não cita ``{formatos}``).

``expand`` também aceita uma lista de nomes (D120 item 3): as buscas são o produto das listas,
na ordem dada. Com ``expand: [formatos, regiao]``, ``"formatos": ["brochura", "digital"]`` e
``"regiao": ["sul", "norte"]`` saem quatro buscas: brochura/sul, brochura/norte, digital/sul e
digital/norte. No máximo um dos parâmetros de ``expand`` tem caminho próprio.

Um parâmetro de ``expand`` pode ser uma lista de objetos (D121 item 2), declarado em
``expand_objects`` com as chaves de cada objeto. As chaves de cada elemento são somadas aos
parâmetros daquela busca, juntas (sem produto entre elas)::

    search:
      path: ["{secao}", "{formatos}", "regiao-{regiao}", "{loja}"]
      expand: [formatos, pontos]
      expand_objects:
        pontos: [regiao, loja]

Com ``"formatos": ["brochura"]`` e ``"pontos": [{"regiao": "sul", "loja": "centro"},
{"regiao": "norte", "loja": "porto"}]`` saem duas buscas: ``.../brochura/regiao-sul/centro`` e
``.../brochura/regiao-norte/porto`` (nunca sul/porto nem norte/centro).
"""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any
from urllib.parse import parse_qsl, quote, urlencode, urlsplit, urlunsplit

from scraper_engine.errors import ParamsError
from scraper_engine.spec.models import MARCADOR, Conversao, PaginationSpec, SourceSpec

log = logging.getLogger("scraper_engine.busca")

#: Fração de ``max_requests_per_run`` acima da qual buscas x páginas gera aviso (S2, 4.4).
FRACAO_AVISO_ORCAMENTO = 0.75

#: Nome do aviso de orçamento apertado na carga (D81). Nome não fixado pelos docs.
AVISO_ORCAMENTO = "budget_over_75pct"


@dataclass(frozen=True)
class BuscaMontada:
    """Uma busca da run: a URL da 1ª página e como chegar às seguintes."""

    url: str
    pagination: PaginationSpec | None = None

    def url_da_pagina(self, n: int) -> str:
        """URL da página ``n`` (contando de 1). A 1ª vai sem o parâmetro de página."""
        if n < 1:
            raise ValueError("página começa em 1")
        if n == 1 or self.pagination is None:
            return self.url
        partes = urlsplit(self.url)
        consulta = [(k, v) for k, v in parse_qsl(partes.query, keep_blank_values=True)]
        consulta.append((self.pagination.param, str(self.pagination.start + n - 1)))
        return urlunsplit(partes._replace(query=urlencode(consulta)))


def _vazio(valor: Any) -> bool:
    return valor is None or (isinstance(valor, (list, tuple)) and len(valor) == 0)


def _texto(valor: Any) -> str:
    if isinstance(valor, bool):
        return "true" if valor else "false"
    return str(valor)


def converte(valor: Any, conversao: Conversao, nome: str) -> str:
    """Aplica a conversão nomeada (``Conversao``) ao valor de um parâmetro."""
    if conversao == "str":
        if isinstance(valor, (dict, list, tuple)):
            raise ParamsError(f"parâmetro {nome!r}: valor composto não vai para a URL")
        return _texto(valor)
    if isinstance(valor, bool) or not isinstance(valor, int):
        raise ParamsError(f"parâmetro {nome!r}: {conversao} exige inteiro, recebeu {valor!r}")
    if conversao == "cents_to_units_floor":
        return str(valor // 100)
    return str(-(-valor // 100))


def _segmento(
    seg: str, valores: Mapping[str, Any], maps: Mapping[str, Mapping[str, str]]
) -> str | None:
    """Preenche os marcadores; ``None`` se algum deles não tem valor (segmento omitido)."""
    partes: list[str] = []
    fim = 0
    for m in MARCADOR.finditer(seg):
        nome = m.group(1)
        valor = valores.get(nome)
        if _vazio(valor):
            return None
        if isinstance(valor, (dict, list, tuple)):
            raise ParamsError(
                f"parâmetro {nome!r} é lista: só o parâmetro de expand gera várias buscas"
            )
        texto = _texto(valor)
        if nome in maps:
            if texto not in maps[nome]:
                aceitos = ", ".join(sorted(maps[nome]))
                raise ParamsError(
                    f"valor {texto!r} de {nome!r} não tem caminho na spec (aceitos: {aceitos})"
                )
            trecho = maps[nome][texto]
        else:
            trecho = quote(texto, safe="")
        partes.append(quote(seg[fim : m.start()], safe="/-_.~") + trecho)
        fim = m.end()
    partes.append(quote(seg[fim:], safe="/-_.~"))
    return "".join(partes).strip("/")


def _confere_objeto(nome: str, valor: Any, chaves: Sequence[str]) -> None:
    """D121 item 2: o elemento de um parâmetro de ``expand_objects`` tem exatamente ``chaves``."""
    if not isinstance(valor, Mapping):
        raise ParamsError(
            f"parâmetro {nome!r}: cada elemento deve ser um objeto, recebeu {valor!r}"
        )
    if set(valor) != set(chaves):
        esperadas = ", ".join(chaves)
        recebidas = ", ".join(sorted(str(k) for k in valor))
        raise ParamsError(
            f"parâmetro {nome!r}: objeto com as chaves {recebidas}, esperado {esperadas}"
        )


def monta_buscas(spec: SourceSpec, params: Mapping[str, Any]) -> list[BuscaMontada]:
    """Monta as buscas da run a partir de ``params`` já validados (D78, D80).

    Uma busca por elemento do parâmetro de ``search.expand``; com uma lista de parâmetros, uma
    por combinação, no produto das listas na ordem dada (D120 item 3), sem repetir elemento.
    Parâmetro de ``expand`` ausente ou com lista vazia não multiplica. O elemento com entrada
    em ``search.expand_paths`` usa aquele caminho (D94). O elemento de um parâmetro de
    ``search.expand_objects`` é um objeto com exatamente as chaves declaradas, somadas aos
    parâmetros daquela busca (D121 item 2). Erros (valor sem caminho, lista fora de
    ``expand``, objeto com outras chaves, conversão impossível) levantam ``ParamsError``. A
    spec sem ``search`` também é ``ParamsError``.
    """
    search = spec.search
    if search is None:
        raise ParamsError(f"a spec da fonte {spec.source!r} não tem bloco search: use --url")
    base = (search.base_url or spec.base_url or "").rstrip("/")
    variantes: list[Mapping[str, Any]] = [params]
    for nome in search.nomes_expand():
        lista = params.get(nome)
        if _vazio(lista):
            continue
        if not isinstance(lista, (list, tuple)):
            raise ParamsError(f"parâmetro {nome!r} deve ser uma lista")
        vistos: list[Any] = []
        for v in lista:
            if v not in vistos:
                vistos.append(v)
        chaves = search.expand_objects.get(nome)
        if chaves is None:
            variantes = [{**anterior, nome: v} for anterior in variantes for v in vistos]
            continue
        for v in vistos:
            _confere_objeto(nome, v, chaves)
        variantes = [{**anterior, nome: v, **v} for anterior in variantes for v in vistos]
    com_caminho = search.param_com_caminho()
    buscas: list[BuscaMontada] = []
    for valores in variantes:
        # D94: o valor do parâmetro de expand pode ter caminho próprio; senão, ``path``.
        caminho = search.caminho_para(valores.get(com_caminho)) if com_caminho else search.path
        segmentos = [s for s in (_segmento(seg, valores, search.maps) for seg in caminho) if s]
        url = "/".join([base, *segmentos])
        consulta = [
            (chave, converte(valores[q.param], q.convert, q.param))
            for chave, q in search.query.items()
            if not _vazio(valores.get(q.param))
        ]
        if consulta:
            url += "?" + urlencode(consulta)
        buscas.append(BuscaMontada(url=url, pagination=spec.pagination))
    return buscas


def requisicoes_previstas(spec: SourceSpec, n_buscas: int, max_pages: int | None = None) -> int:
    """Teto de requisições da run: ``n_buscas x páginas`` (D81, D120 item 5).

    As páginas são ``max_pages`` ou, sem ele, ``pagination.max_pages`` da spec (1 sem
    paginação), o mesmo teto do ``Pipeline.run_buscas``.
    """
    if max_pages is None:
        max_pages = spec.pagination.max_pages if spec.pagination is not None else 1
    return n_buscas * max_pages


def orcamento_apertado(spec: SourceSpec, n_buscas: int, max_pages: int) -> bool:
    """Se ``n_buscas x max_pages`` passa de 75% de ``max_requests_per_run`` (D81, S2 4.4)."""
    teto = spec.fetch.rate_limit.max_requests_per_run
    return n_buscas * max_pages > FRACAO_AVISO_ORCAMENTO * teto


def urls_das_buscas(buscas: Sequence[BuscaMontada]) -> list[str]:
    """URLs da 1ª página de cada busca."""
    return [b.url for b in buscas]
