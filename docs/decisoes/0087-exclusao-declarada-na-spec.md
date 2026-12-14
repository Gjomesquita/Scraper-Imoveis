# D87: Exclusão de itens declarada na spec (camada 1)

- Data: 2026-12-10
- Estado: Decidido

## Contexto

A verificação ao vivo de 2026-12-10 (`docs/fontes/olx-imoveis.md`) mostrou 7 anúncios de lançamento (com a propriedade `property_developer_name`) injetados nas posições 6, 13, 20, 27, 34, 41 e 48 de toda listagem, com o `listingCategoryId` da página e preço de venda; pela D32 viravam aluguel de R$ 289.880 por mês. Nos 900 anúncios medidos (450 ao vivo, 450 das PoCs) há 63 injetados, 0 nas PoCs.

## Decisão

O bloco `extract` ganha `exclude: [{motivo, quando}]`, avaliado no item **bruto**, logo depois do `require`. Operadores genéricos: `exists`, `equals`, `in` e par nome/valor numa lista (com `from`, `name_key`, `value_key`, como em `attributes`). O item excluído é contado como `exclude:<motivo>` e **sai do denominador** do `min_valid_ratio` (S2-5, D74). Na OLX: `motivo: lancamento_injetado` quando a lista `properties` tiver `property_developer_name`.

## Consequências

Cada fonte declara os próprios sinais; o engine continua agnóstico (D2). Uma injeção nova vira uma regra nova na spec.
