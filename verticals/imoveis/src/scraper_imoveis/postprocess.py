"""Pós-processamento da vertical de imóveis: regras que o motor genérico não conhece.

Cada função é pura: recebe o item normalizado pela spec e o contexto da run, devolve um item
NOVO (não altera o de entrada) ou levanta ``Descartar(motivo)``. O engine conta o descarte como
``pos:<motivo>``. Nenhuma regra lê ``titulo`` (D18/I5): o título é texto livre do anunciante.

Ordem (``POSPROCESSADORES``):

1. ``definir_finalidade``: precisa vir antes de tudo que usa ``finalidade`` ou os preços.
2. ``conferir_coerencia`` (D88, camada 2): logo depois da finalidade e antes dos filtros da
   busca, para que o item incoerente seja contado pelo defeito dele (``finalidade_conflitante``,
   ``tipo_conflitante``), e não por um filtro que por acaso também o tiraria.
3. ``filtrar_finalidade``, 4. ``filtrar_localizacao``, 5. ``filtrar_minimos`` e
   6. ``filtrar_preco_e_tipo``: descartam cedo, antes do cálculo.
7. ``calcular_total_mensal``: só para os itens que sobraram.
8. ``mover_sem_coluna``: por último, porque os anteriores ainda leem ``categoria_id`` no nível
   de cima.

Antes dos pós-processadores, a spec da fonte já tirou os itens com sinal conhecido de injeção
(``extract.exclude``, D87, camada 1); ``conferir_coerencia`` é a rede de segurança para as
injeções ainda sem regra.

Os filtros leem os parâmetros de busca (``ContextoPos.params``): sem ``--url``, já validados por
``ParamsImoveis`` (``params.py``, D77/D78); com ``--url``, como vieram (D54/D80).

Nomes: os campos do item são os nomes das colunas de ``anuncio`` e ``oferta``
(``docs/plano/07-dicionario-de-dados.md``, 4.4 e 4.5). Campo da spec sem coluna própria vai para
``atributos``, que a plataforma grava em ``oferta.atributos_json`` (D39).

Decisão sobre ``total_mensal_cent``: a chave está SEMPRE presente; vale ``None`` em venda e em
finalidade desconhecida. Assim todo item tem as mesmas chaves na mesma ordem (JSONL estável e
igual à coluna gerada ``oferta.total_mensal_cent``, que é ``NULL`` em venda). O critério
"``total_mensal`` ausente em venda" do plano é lido como "sem valor" (nulo), não como chave omitida.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from scraper_engine import ContextoPos, Descartar

Item = dict[str, Any]
PosProcessador = Callable[[Item, ContextoPos], Item]

_PACOTE = Path(__file__).parent

# D32: listingCategoryId da OLX. Outras fontes declaram a própria regra (por enquanto só OLX).
# D92: 1100 (terrenos) é sempre venda. 1120 (comércio) é aluguel, mas fica sem mapeamento até
# decisão nova: o item sai com a finalidade e os preços nulos, como categoria desconhecida.
FINALIDADE_POR_CATEGORIA: Mapping[str, str] = {"1001": "venda", "1002": "aluguel", "1100": "venda"}

# D88: categorias que só têm um tipo de imóvel; item de outro tipo é ``tipo_conflitante``.
TIPO_UNICO_POR_CATEGORIA: Mapping[str, str] = {"1100": "terreno"}

# D88: prefixo de finalidade no texto do tipo da fonte ("Venda - apartamento padrão").
_PREFIXO_FINALIDADE = re.compile(r"^(venda|aluguel)\b")

# D39: campos da spec sem coluna na ``oferta``; vão para ``atributos`` (``atributos_json``).
CAMPOS_SEM_COLUNA: tuple[str, ...] = ("renovado_ha_s", "categoria_id")


def caminho_vertical() -> Path:
    """Caminho do ``vertical.yaml`` (schema da vertical, D49)."""
    return _PACOTE / "vertical.yaml"


def caminho_spec(nome: str) -> Path:
    """Caminho da spec de uma fonte, ex. ``caminho_spec("olx-imoveis")``."""
    arquivo = nome if nome.endswith(".yaml") else f"{nome}.yaml"
    return _PACOTE / "sources" / arquivo


def _substituir(item: Item, chave: str, novos: Mapping[str, Any]) -> Item:
    """Cópia de ``item`` com ``chave`` trocada, na mesma posição, pelos pares de ``novos``.

    Se ``chave`` não existir, os pares vão para o fim. Chaves de ``novos`` que já existiam em
    outra posição são movidas para cá.
    """
    saida: Item = {}
    inseriu = False
    for k, v in item.items():
        if k == chave:
            saida.update(novos)
            inseriu = True
        elif k not in novos:
            saida[k] = v
    if not inseriu:
        saida.update(novos)
    return saida


def definir_finalidade(item: Item, ctx: ContextoPos) -> Item:
    """D32/D19: ``categoria_id`` define a finalidade; ``preco`` (D48) vira ``preco_venda_cent``
    ou ``preco_aluguel_cent``.

    Categoria desconhecida: ``finalidade`` nula e os dois preços nulos. ``categoria_id`` é mantido.
    """
    categoria = item.get("categoria_id")
    finalidade = None if categoria is None else FINALIDADE_POR_CATEGORIA.get(str(categoria))
    preco = item.get("preco")
    return _substituir(
        item,
        "preco",
        {
            "finalidade": finalidade,
            "preco_venda_cent": preco if finalidade == "venda" else None,
            "preco_aluguel_cent": preco if finalidade == "aluguel" else None,
        },
    )


def prefixo_de_finalidade(tipo_bruto: Any) -> str | None:
    """D88: ``venda`` ou ``aluguel`` se o texto do tipo começa com "Venda" ou "Aluguel".

    A comparação ignora acento, caixa e espaços nas pontas (``normalizar_nome``) e exige a
    palavra inteira. Sem prefixo (``"Terrenos"``, nulo), ``None``.
    """
    if tipo_bruto is None:
        return None
    m = _PREFIXO_FINALIDADE.match(normalizar_nome(str(tipo_bruto)))
    return m.group(1) if m else None


def conferir_coerencia(item: Item, ctx: ContextoPos) -> Item:
    """D88 (camada 2): invariantes de coerência do item, depois de ``definir_finalidade``.

    1. **Finalidade contra prefixo:** se ``atributos.tipo_imovel_bruto`` começa com "Venda" ou
       "Aluguel" e isso diverge da finalidade definida pela categoria, ``finalidade_conflitante``.
       Sem prefixo, ou sem finalidade (categoria sem mapeamento, como comércio na D92), não
       confere. O prefixo só confere; quem define a finalidade continua sendo a categoria (D32).
    2. **Tipo contra categoria:** numa categoria de um tipo só (``TIPO_UNICO_POR_CATEGORIA``,
       1100 = terreno), item com ``atributos.tipo_imovel`` de outro tipo é ``tipo_conflitante``.
       Item sem tipo não confere.

    Não depende dos parâmetros: vale também com ``--url`` e sem filtros.
    """
    atributos = item.get("atributos") or {}
    finalidade = item.get("finalidade")
    prefixo = prefixo_de_finalidade(atributos.get("tipo_imovel_bruto"))
    if finalidade is not None and prefixo is not None and prefixo != finalidade:
        raise Descartar("finalidade_conflitante")
    categoria = item.get("categoria_id")
    unico = None if categoria is None else TIPO_UNICO_POR_CATEGORIA.get(str(categoria))
    tipo = atributos.get("tipo_imovel")
    if unico is not None and tipo is not None and tipo != unico:
        raise Descartar("tipo_conflitante")
    return dict(item)


def calcular_total_mensal(item: Item, ctx: ContextoPos) -> Item:
    """D19: aluguel + condomínio + IPTU, em centavos, só quando há ``preco_aluguel_cent``.

    Condomínio ou IPTU ausentes contam 0 (o total é um limite inferior); ``0`` informado também
    conta 0, mas continua distinto de ``None`` nos atributos. Sem aluguel, ``total_mensal_cent``
    é ``None``. Mesma regra da coluna gerada ``oferta.total_mensal_cent``.
    """
    aluguel = item.get("preco_aluguel_cent")
    total: int | None = None
    if aluguel is not None:
        atributos = item.get("atributos") or {}
        condominio = int(atributos.get("condominio_cent") or 0)
        total = int(aluguel) + condominio + int(atributos.get("iptu_cent") or 0)
    if "preco_aluguel_cent" not in item:
        return {**item, "total_mensal_cent": total}
    return _substituir(
        item, "preco_aluguel_cent", {"preco_aluguel_cent": aluguel, "total_mensal_cent": total}
    )


def filtrar_finalidade(item: Item, ctx: ContextoPos) -> Item:
    """Com ``params["finalidade"]`` informado, descarta o item de outra finalidade (ou sem ela)."""
    desejada = ctx.params.get("finalidade")
    if desejada is not None and item.get("finalidade") != desejada:
        raise Descartar("finalidade_diferente")
    return dict(item)


def normalizar_nome(texto: str) -> str:
    """Forma de comparação de nomes de lugar: sem acento, ``casefold`` e espaços colapsados.

    ``"  São   Paulo "`` -> ``"sao paulo"``.
    """
    decomposto = unicodedata.normalize("NFKD", texto)
    sem_acento = "".join(c for c in decomposto if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", sem_acento.casefold()).strip()


def _nome_ou_none(valor: Any) -> str | None:
    if valor is None:
        return None
    nome = normalizar_nome(str(valor))
    return nome or None


def _uf_ou_none(valor: Any) -> str | None:
    if valor is None:
        return None
    uf = str(valor).strip().upper()
    return uf or None


def filtrar_localizacao(item: Item, ctx: ContextoPos) -> Item:
    """D20/D50: filtro de cidade e bairro depois da extração (a OLX só filtra por estado).

    Params: ``cidades`` (lista de ``{"uf", "nome"}``, D120 item 1) e ``bairros`` (lista de str).
    Lista vazia ou ausente não filtra (com ``--url`` os parâmetros não passam pelo modelo). O
    item passa se o par (UF, cidade normalizada) dele está na lista (D120 item 2) e, com
    ``bairros``, se o bairro normalizado está na lista. Item sem UF ou sem cidade é
    ``sem_cidade``; sem bairro, ``sem_bairro``.
    """
    cidades = ctx.params.get("cidades")
    if cidades:
        do_item = _nome_ou_none(item.get("cidade"))
        uf = _uf_ou_none(item.get("uf"))
        if do_item is None or uf is None:
            raise Descartar("sem_cidade")
        pares = {(str(c["uf"]).strip().upper(), normalizar_nome(str(c["nome"]))) for c in cidades}
        if (uf, do_item) not in pares:
            raise Descartar("cidade_diferente")
    bairros = ctx.params.get("bairros")
    if bairros:
        do_item = _nome_ou_none(item.get("bairro"))
        if do_item is None:
            raise Descartar("sem_bairro")
        if do_item not in {normalizar_nome(str(b)) for b in bairros}:
            raise Descartar("bairro_diferente")
    return dict(item)


#: D79: mínimos que a URL ainda não carrega, filtrados depois da extração.
#: Parâmetro -> (atributo do item, sufixo do motivo de descarte).
MINIMOS: Mapping[str, tuple[str, str]] = {
    "quartos_min": ("quartos", "quartos"),
    "area_min_m2": ("area_m2", "area"),
    "vagas_min": ("vagas", "vagas"),
}


def filtrar_minimos(item: Item, ctx: ContextoPos) -> Item:
    """D79: ``quartos_min``, ``area_min_m2`` e ``vagas_min`` como filtro depois da extração.

    Compara com ``atributos.quartos``, ``atributos.area_m2`` e ``atributos.vagas`` (``>=``).
    Como no filtro de cidade (D50), item sem o atributo (nulo ou ausente) é descartado quando o
    mínimo correspondente existe: ``sem_<x>``; abaixo do mínimo: ``<x>_abaixo_do_minimo``.
    """
    atributos = item.get("atributos") or {}
    for param, (atributo, nome) in MINIMOS.items():
        minimo = ctx.params.get(param)
        if minimo is None:
            continue
        valor = atributos.get(atributo)
        if valor is None:
            raise Descartar(f"sem_{nome}")
        if float(valor) < float(minimo):
            raise Descartar(f"{nome}_abaixo_do_minimo")
    return dict(item)


def filtrar_preco_e_tipo(item: Item, ctx: ContextoPos) -> Item:
    """D85: faixa de preço e tipos também depois da extração.

    Cobre a diferença de arredondamento de ``ps``/``pe`` (reais inteiros) e as runs com
    ``--url``, em que a URL não carrega os parâmetros. O preço comparado é o da finalidade do
    item (``preco_venda_cent`` ou ``preco_aluguel_cent``). Com faixa pedida, item sem preço é
    descartado (``sem_preco``), como na D50; com tipos pedidos, item sem tipo é ``sem_tipo``.
    """
    mn = ctx.params.get("preco_min_cent")
    mx = ctx.params.get("preco_max_cent")
    if mn is not None or mx is not None:
        preco = item.get("preco_venda_cent")
        if preco is None:
            preco = item.get("preco_aluguel_cent")
        if preco is None:
            raise Descartar("sem_preco")
        if mn is not None and preco < mn:
            raise Descartar("preco_abaixo_do_minimo")
        if mx is not None and preco > mx:
            raise Descartar("preco_acima_do_maximo")
    tipos = ctx.params.get("tipos")
    if tipos:
        tipo = (item.get("atributos") or {}).get("tipo_imovel")
        if tipo is None:
            raise Descartar("sem_tipo")
        if tipo not in tipos:
            raise Descartar("tipo_diferente")
    return dict(item)


def mover_sem_coluna(item: Item, ctx: ContextoPos) -> Item:
    """D39: move os ``CAMPOS_SEM_COLUNA`` do nível de cima para o fim de ``atributos``.

    O valor não muda (nulo continua nulo, com a chave presente). Campo ausente no item não cria
    chave em ``atributos``.
    """
    movidos = {k: item[k] for k in CAMPOS_SEM_COLUNA if k in item}
    saida = {k: v for k, v in item.items() if k not in movidos}
    if movidos:
        saida["atributos"] = {**(item.get("atributos") or {}), **movidos}
    return saida


POSPROCESSADORES: tuple[PosProcessador, ...] = (
    definir_finalidade,
    conferir_coerencia,
    filtrar_finalidade,
    filtrar_localizacao,
    filtrar_minimos,
    filtrar_preco_e_tipo,
    calcular_total_mensal,
    mover_sem_coluna,
)
"""Ordem de aplicação no ``Pipeline`` (ver docstring do módulo)."""
