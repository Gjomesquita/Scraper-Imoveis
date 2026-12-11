# D88: Invariantes de coerência da vertical de imóveis (camada 2)

- Data: 2026-12-10
- Estado: Decidido

## Contexto

A verificação ao vivo de 2026-12-10 (`docs/fontes/olx-imoveis.md`) mostrou 7 anúncios de lançamento (com a propriedade `property_developer_name`) injetados nas posições 6, 13, 20, 27, 34, 41 e 48 de toda listagem, com o `listingCategoryId` da página e preço de venda; pela D32 viravam aluguel de R$ 289.880 por mês. Nos 900 anúncios medidos (450 ao vivo, 450 das PoCs) há 63 injetados, 0 nas PoCs. Nas páginas de aluguel, 42 injetados têm `real_estate_type` "Venda - ..." com categoria 1002; nas de venda, categoria e prefixo concordam.

## Decisão

Pós-processador da vertical, depois de `definir_finalidade`: (1) **finalidade contra prefixo**: se `tipo_imovel_bruto` começa com "Venda" ou "Aluguel" e isso diverge da finalidade da categoria, o item é descartado como `finalidade_conflitante`; sem prefixo, não confere. O prefixo só confere, não define a finalidade (a D32 continua valendo). (2) **tipo contra categoria**: numa categoria que só tem um tipo (1100 = terreno), item de outro tipo é descartado como `tipo_conflitante`.

## Consequências

É a rede de segurança para injeções ainda sem regra na camada 1. Nos 900 anúncios medidos, 0 descartes por engano.
