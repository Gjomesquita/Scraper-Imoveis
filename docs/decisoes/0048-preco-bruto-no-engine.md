# D48: o engine emite o preço bruto; a finalidade é da vertical

- Data: 2026-12-07
- Estado: Decidido

## Contexto

A D32 define a finalidade pelo `listingCategoryId` e a D19 separa `preco_venda` de `preco_aluguel`. Essas regras são do domínio de imóveis, e o engine é agnóstico (D2).

## Decisão

O engine emite `preco` (em centavos) e `categoria_id` como campos comuns da spec. Separar `preco_venda` e `preco_aluguel`, calcular `total_mensal` e filtrar cidade e bairro é do pós-processador da vertical (fatia S3).

## Consequências

Um teste varre o código do engine e falha se aparecerem termos de imóveis ou da OLX.
