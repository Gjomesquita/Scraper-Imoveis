"""Textos de notificação da vertical de imóveis (D124 item 6) lidos pela plataforma.

Fica na raiz porque cruza pacotes: o ``notificacao.yaml`` mora em ``scraper_imoveis`` (ao lado
do ``vertical.yaml``, empacotado junto pelo hatch) e quem o lê é a plataforma, que acha a
vertical pelo entry point (D55).
"""

from __future__ import annotations

import scraper_imoveis
from scraper_platform.notificacoes import ARQUIVO_TEXTOS, TEXTOS_PADRAO, textos_da_vertical
from scraper_platform.notificacoes.textos import (
    EventoTexto,
    carregar_textos,
    corpo_novidades,
    titulo_novidades,
)


def test_o_arquivo_fica_ao_lado_do_vertical_yaml() -> None:
    pasta = scraper_imoveis.VERTICAL.vertical_yaml.parent
    assert (pasta / ARQUIVO_TEXTOS).is_file()
    # Dentro do pacote: o wheel (hatch, `packages = ["src/scraper_imoveis"]`) o leva junto.
    assert pasta.name == "scraper_imoveis"


def test_textos_da_vertical_instalada() -> None:
    textos = textos_da_vertical("imoveis")
    pasta = scraper_imoveis.VERTICAL.vertical_yaml.parent
    assert textos == carregar_textos(pasta / ARQUIVO_TEXTOS)
    assert textos is not TEXTOS_PADRAO
    assert textos.campos_preco == ("preco_aluguel_cent", "preco_venda_cent")

    assert titulo_novidades(textos, "Casas em Bauru", 3) == "Casas em Bauru"
    novos = [EventoTexto("novo", f"Casa {i}") for i in range(2)]
    queda = [EventoTexto("queda_preco", "Casa 9", dados={"de_cent": 40000000, "para_cent": 1})]
    assert corpo_novidades(textos, "M", novos) == "2 imóveis novos"
    assert corpo_novidades(textos, "M", novos[:1] + queda) == "1 imóvel novo e 1 queda de preço"
    assert corpo_novidades(textos, "M", [EventoTexto("novo", "Casa 1", 35000000)]) == (
        "Imóvel novo: Casa 1, R$ 350.000"
    )
    assert corpo_novidades(textos, "M", [EventoTexto("novo", "Casa 1")]) == (
        "Imóvel novo: Casa 1, preço não informado"
    )
    assert corpo_novidades(textos, "M", queda) == "Preço caiu: Casa 9, de R$ 400.000 para R$ 0,01"
