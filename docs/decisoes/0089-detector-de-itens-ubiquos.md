# D89: Detector de itens ubíquos, só aviso (camada 3)

- Data: 2026-12-10
- Estado: Decidido

## Contexto

A verificação ao vivo de 2026-12-10 (`docs/fontes/olx-imoveis.md`) mostrou 7 anúncios de lançamento (com a propriedade `property_developer_name`) injetados nas posições 6, 13, 20, 27, 34, 41 e 48 de toda listagem, com o `listingCategoryId` da página e preço de venda; pela D32 viravam aluguel de R$ 289.880 por mês. Nos 900 anúncios medidos (450 ao vivo, 450 das PoCs) há 63 injetados, 0 nas PoCs.

## Decisão

O engine emite o aviso `itens_ubiquos`, com os ids, quando o mesmo id aparece em 2 ou mais buscas da run **ou** na mesma posição em 2 ou mais páginas da mesma busca. Avalia os itens que sobraram depois da camada 1. Não descarta nada (risco de falso positivo) e não muda o código de saída (D66).

## Consequências

Serve para descobrir a próxima injeção e transformá-la em regra da camada 1. Complementa D75 e D86.
