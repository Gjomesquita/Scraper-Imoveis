"""Textos das notificações de novidades, por vertical (D124 item 6).

A vertical põe um ``notificacao.yaml`` na pasta do seu ``vertical.yaml``; a plataforma o lê
(o motor não sabe de notificações). Formato, todas as chaves opcionais (o que faltar fica com
o texto padrão da plataforma, ``TEXTOS_PADRAO``)::

    titulo: "{monitoramento}"                 # marcadores: monitoramento, n
    novos:  { um: "1 novidade", varios: "{n} novidades" }            # monitoramento, n
    quedas: { um: "1 queda de preço", varios: "{n} quedas de preço" } # monitoramento, n
    juncao: " e "
    um_novo: "{anuncio}, {preco}"              # só um evento, e é novidade: anuncio, preco
    uma_queda: "{anuncio}: de {de} para {para}"   # só uma queda: anuncio, de, para
    preco:
      campos: [preco_aluguel_cent]             # colunas da oferta atual; vale a 1ª não nula
      ausente: "preço não informado"

Pluralização simples: ``um`` quando ``n == 1``, ``varios`` nos demais. Marcador fora da lista
de cada texto é erro na leitura (``TextosError``), não no envio. Preço nulo (ou dado de evento
sem preço) vira o texto de ``preco.ausente``; nunca derruba a notificação. Valores em reais
no formato brasileiro (``R$ 2.500``; centavos só quando há).
"""

from __future__ import annotations

import string
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import yaml

#: Nome do arquivo, ao lado do ``vertical.yaml`` (D124 item 6).
ARQUIVO_TEXTOS = "notificacao.yaml"


class TextosError(ValueError):
    """``notificacao.yaml`` malformado."""


@dataclass(frozen=True)
class Plural:
    """Singular (``n == 1``) e plural."""

    um: str
    varios: str

    def para(self, n: int, **valores: Any) -> str:
        return (self.um if n == 1 else self.varios).format(n=n, **valores)


@dataclass(frozen=True)
class TextosNotificacao:
    titulo: str = "{monitoramento}"
    novos: Plural = field(default_factory=lambda: Plural("1 novidade", "{n} novidades"))
    quedas: Plural = field(
        default_factory=lambda: Plural("1 queda de preço", "{n} quedas de preço")
    )
    juncao: str = " e "
    #: Corpo quando o lote tem um só evento, e ele é novidade (``None``: usa a contagem).
    um_novo: str | None = None
    #: Corpo quando o lote tem uma só queda de preço (``None``: usa a contagem).
    uma_queda: str | None = None
    #: Colunas da oferta atual de onde sai o ``{preco}`` de ``um_novo``.
    campos_preco: tuple[str, ...] = ()
    preco_ausente: str = "preço não informado"


#: Texto genérico da plataforma, usado sem ``notificacao.yaml``.
TEXTOS_PADRAO = TextosNotificacao()

#: Marcadores aceitos em cada texto.
_MARCADORES: Mapping[str, frozenset[str]] = {
    "titulo": frozenset({"monitoramento", "n"}),
    "plural": frozenset({"monitoramento", "n"}),
    "juncao": frozenset(),
    "um_novo": frozenset({"monitoramento", "anuncio", "preco"}),
    "uma_queda": frozenset({"monitoramento", "anuncio", "de", "para"}),
    "preco_ausente": frozenset(),
}


def _texto(dados: Mapping[str, Any], chave: str, tipo: str, origem: str) -> str | None:
    if chave not in dados or dados[chave] is None:
        return None
    valor = dados[chave]
    if not isinstance(valor, str):
        raise TextosError(f"{origem}: {chave} deve ser texto")
    aceitos = _MARCADORES[tipo]
    try:
        campos = [nome for _, nome, _, _ in string.Formatter().parse(valor) if nome is not None]
    except ValueError as exc:
        raise TextosError(f"{origem}: {chave} malformado ({exc})") from None
    for nome in campos:
        if nome not in aceitos:
            permitidos = ", ".join(sorted(aceitos)) or "nenhum"
            raise TextosError(f"{origem}: {chave} usa {{{nome}}}; marcadores aceitos: {permitidos}")
    return valor


def _plural(dados: Mapping[str, Any], chave: str, padrao: Plural, origem: str) -> Plural:
    bloco = dados.get(chave)
    if bloco is None:
        return padrao
    if not isinstance(bloco, Mapping):
        raise TextosError(f"{origem}: {chave} deve ter as chaves um e varios")
    um = _texto(bloco, "um", "plural", f"{origem}: {chave}")
    varios = _texto(bloco, "varios", "plural", f"{origem}: {chave}")
    return Plural(
        um if um is not None else padrao.um, varios if varios is not None else padrao.varios
    )


def textos_de_dados(dados: Any, origem: str = "<memória>") -> TextosNotificacao:
    """Valida o conteúdo já lido do YAML e completa com ``TEXTOS_PADRAO``."""
    if dados is None:
        return TEXTOS_PADRAO
    if not isinstance(dados, Mapping):
        raise TextosError(f"{origem}: o arquivo deve ser um mapeamento YAML na raiz")
    conhecidas = {"titulo", "novos", "quedas", "juncao", "um_novo", "uma_queda", "preco"}
    sobrando = sorted(set(dados) - conhecidas)
    if sobrando:
        raise TextosError(f"{origem}: chaves desconhecidas: {', '.join(map(str, sobrando))}")
    preco = dados.get("preco") or {}
    if not isinstance(preco, Mapping):
        raise TextosError(f"{origem}: preco deve ter as chaves campos e ausente")
    campos: Sequence[Any] = preco.get("campos") or ()
    if isinstance(campos, str) or not all(isinstance(c, str) for c in campos):
        raise TextosError(f"{origem}: preco.campos deve ser uma lista de nomes de coluna")
    p = TEXTOS_PADRAO
    titulo = _texto(dados, "titulo", "titulo", origem)
    juncao = _texto(dados, "juncao", "juncao", origem)
    ausente = _texto(preco, "ausente", "preco_ausente", f"{origem}: preco")
    return replace(
        p,
        titulo=titulo if titulo is not None else p.titulo,
        novos=_plural(dados, "novos", p.novos, origem),
        quedas=_plural(dados, "quedas", p.quedas, origem),
        juncao=juncao if juncao is not None else p.juncao,
        um_novo=_texto(dados, "um_novo", "um_novo", origem),
        uma_queda=_texto(dados, "uma_queda", "uma_queda", origem),
        campos_preco=tuple(campos),
        preco_ausente=ausente if ausente is not None else p.preco_ausente,
    )


def carregar_textos(caminho: Path) -> TextosNotificacao:
    """Lê e valida ``caminho``; ``TextosError`` se ilegível ou malformado."""
    try:
        dados = yaml.safe_load(caminho.read_text(encoding="utf-8"))
    except OSError as exc:
        raise TextosError(f"{caminho}: não foi possível ler ({exc})") from exc
    except yaml.YAMLError as exc:
        raise TextosError(f"{caminho}: YAML malformado ({exc})") from exc
    return textos_de_dados(dados, str(caminho))


def caminho_textos(vertical_yaml: Path) -> Path:
    """Onde a vertical põe os textos: ao lado do ``vertical.yaml``."""
    return vertical_yaml.parent / ARQUIVO_TEXTOS


# ---------------------------------------------------------------------------------- formatação


def formata_reais(centavos: object, ausente: str) -> str:
    """``250000`` -> ``R$ 2.500``; ``250050`` -> ``R$ 2.500,50``; nulo ou não inteiro ->
    ``ausente``."""
    if isinstance(centavos, bool) or not isinstance(centavos, int):
        return ausente
    sinal = "-" if centavos < 0 else ""
    reais, cent = divmod(abs(centavos), 100)
    inteiro = f"{reais:,}".replace(",", ".")
    return f"{sinal}R$ {inteiro}" + (f",{cent:02d}" if cent else "")


@dataclass(frozen=True)
class EventoTexto:
    """O que o texto usa de um evento: tipo, título do anúncio, preço e dados da queda."""

    tipo: str
    anuncio: str
    preco_cent: int | None = None
    dados: Mapping[str, Any] | None = None


def titulo_novidades(textos: TextosNotificacao, monitoramento: str, n: int) -> str:
    return textos.titulo.format(monitoramento=monitoramento, n=n)


def corpo_novidades(
    textos: TextosNotificacao, monitoramento: str, eventos: Sequence[EventoTexto]
) -> str:
    """Uma frase para o lote: o anúncio, se for um evento só e houver texto para ele; senão a
    contagem de novidades e de quedas, unidas por ``juncao``."""
    novos = [e for e in eventos if e.tipo == "novo"]
    quedas = [e for e in eventos if e.tipo == "queda_preco"]
    ausente = textos.preco_ausente
    if len(novos) == 1 and not quedas and textos.um_novo is not None:
        e = novos[0]
        return textos.um_novo.format(
            monitoramento=monitoramento,
            anuncio=e.anuncio,
            preco=formata_reais(e.preco_cent, ausente),
        )
    if len(quedas) == 1 and not novos and textos.uma_queda is not None:
        e = quedas[0]
        dados = e.dados or {}
        return textos.uma_queda.format(
            monitoramento=monitoramento,
            anuncio=e.anuncio,
            de=formata_reais(dados.get("de_cent"), ausente),
            para=formata_reais(dados.get("para_cent"), ausente),
        )
    partes = []
    if novos:
        partes.append(textos.novos.para(len(novos), monitoramento=monitoramento))
    if quedas:
        partes.append(textos.quedas.para(len(quedas), monitoramento=monitoramento))
    return textos.juncao.join(partes)
