# D78: Bloco `search` da spec e modelo de parâmetros pelo registro da vertical

- Data: 2026-12-07
- Estado: Decidido

## Contexto

O S1 (`02`, 7.2) pôs na spec o mapa de categorias, o caminho `estado-{uf}` e os parâmetros de consulta. O engine não pode importar a vertical (D2, D55) para validar `--params`.

## Decisão

A spec ganha um bloco genérico `search`: modelo de caminho com marcadores `{parametro}`, mapas de valor para segmento de caminho, parâmetros de consulta com conversão nomeada (por exemplo centavos para reais) e o nome do parâmetro de página. O `VerticalRegistrada` (D55) passa a levar também o modelo de parâmetros da vertical; o engine valida `--params` com ele antes de montar as URLs.

## Consequências

Os termos da OLX (`imoveis/venda`, `estado-{uf}`, `ps`, `pe`, `o`) ficam só na spec.
