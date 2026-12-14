# D92: Terreno é sempre venda; comércio é aluguel, mas fica de fora

- Data: 2026-12-10
- Estado: Decidido

## Contexto

Decisão do autor depois da verificação de 2026-12-10, que mostrou o payload de terrenos (1100, `real_estate_type` = `Terrenos`) e de comércio (1120, 43 de 50 sem `real_estate_type`). Pela D32 os dois ficavam sem finalidade e com os preços nulos.

## Decisão

Complementa a D32: a categoria **1100 significa `venda`**. O tipo `terreno` volta a ser aceito na busca (substitui, só para terreno, a recusa da D79 e da D85); a URL é `/imoveis/terrenos/estado-{uf}`, e o modelo recusa `terreno` com `finalidade: aluguel`. **Comércio (1120) significa aluguel**, mas continua recusado na busca e sem mapeamento de finalidade até decisão nova.

## Consequências

D79 e D85 ficam valendo para comércio e `outro`.
