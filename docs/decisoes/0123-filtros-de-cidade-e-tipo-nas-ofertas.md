# D123: Filtros de cidade e tipo na lista de ofertas

- Data: 2026-12-13
- Estado: Decidido

## Contexto

A lista de ofertas filtra por UF e preço no front, sobre a lista inteira (D115 item 9, D112 item 6, D117 item 2; a distância saiu na D119). Com a busca por cidades (D120, D121), um monitoramento traz ofertas de várias cidades e de vários tipos: a primeira execução real (2026-12-13) trouxe 182 ofertas de 4 cidades, entre casas e terrenos. O autor pediu para filtrar por cidade e por tipo.

## Decisão

1. **Filtro de cidade:** escolha simples entre as cidades presentes na lista, exibidas como "Cidade/UF" e comparadas pelo par (UF, cidade). Com uma UF escolhida, só as cidades dela aparecem; trocar a UF limpa a cidade que não for dela.
2. **Filtro de tipo:** escolha simples entre os tipos de imóvel presentes na lista, com o rótulo já usado no cartão da oferta.
3. Os dois ficam no front, junto dos filtros atuais, sobre a lista inteira, sem rota nova.

## Consequências

- Complementa a D115 item 9; a API não muda.
