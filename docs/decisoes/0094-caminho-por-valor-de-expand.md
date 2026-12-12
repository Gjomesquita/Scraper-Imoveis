# D94: Caminho próprio por valor do parâmetro de `expand`

- Data: 2026-12-11
- Estado: Decidido

## Contexto

A D92 aceita terreno na busca, mas a URL da OLX para terreno é `/imoveis/terrenos/estado-{uf}`, sem o segmento da finalidade. O bloco `search` (D78) preenche cada segmento de `path` separadamente e não consegue omitir a finalidade só para um tipo.

## Decisão

O bloco `search` ganha um mapa opcional de caminhos por valor do parâmetro de `expand`: para um valor listado, a busca usa aquela lista de segmentos (com os mesmos marcadores `{parametro}`, `maps` e conversões) no lugar de `path`. Na OLX: `tipos: { terreno: ["terrenos", "estado-{uf}"] }`. Valores não listados seguem `path`.

## Consequências

É genérico e declarado na spec (D2, D78). Complementa D78 e D92; a recusa de terreno com aluguel continua no modelo da vertical.

> **Nota (2026-12-12, D120):** com `expand` em lista, no máximo um dos parâmetros pode ter caminho próprio.
