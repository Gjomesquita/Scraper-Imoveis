# D85: Parâmetros e filtros de imóveis após a S5b

- Data: 2026-12-08
- Estado: Decidido (para terreno, substituído por D92)

## Contexto

A implementação da S5b deixou casos que D77 a D82 não cobriam: `outro` aceito pelo modelo e recusado pela spec, UF validada só pelo formato, preço filtrado só na URL (com arredondamento em reais e sem efeito com `--url`), itens sem atributo quando há mínimo pedido.

## Decisão

1. **Tipos:** o modelo `ParamsImoveis` só aceita `apartamento` e `casa`; `terreno` e `comercial` continuam recusados com a mensagem da D79, e `outro` é recusado por não ter busca própria.
2. **UF:** validada no modelo contra as 27 UFs.
3. **Preço e tipo depois da extração** (`filtrar_preco_e_tipo`), valendo também com `--url`: com faixa pedida, compara o preço da finalidade do item; item sem preço é `sem_preco`, fora da faixa é `preco_abaixo_do_minimo` ou `preco_acima_do_maximo`. Com tipos pedidos, item sem tipo é `sem_tipo` e de outro tipo é `tipo_diferente`.
4. **Item sem quartos, área ou vagas** com mínimo pedido é descartado (`sem_<x>`), como cidade na D50; "5+" conta como 5.
5. **Com `--url`**, os parâmetros não passam pelo modelo: são só filtros (D54, D80).
6. **Página 1** vai sem o parâmetro de página (só `o=2` foi verificado).
7. **`pagination_ignored`** só quando todos os ids da página já foram vistos (D82); a regra de sobreposição acima de 80% do S2 não é adotada.
8. **Robots `strict` com paginação:** adiado (a OLX usa `ignore`).
9. A vertical declara `pydantic` como dependência própria.

## Consequências

Complementa D77 a D82. Na página completa de aluguel das fixtures, o único item sem `real_estate_type` é descartado como `sem_tipo` quando há tipos pedidos.
