# D80: Uma run são várias buscas, cada uma com suas páginas

- Data: 2026-12-07
- Estado: Decidido

## Contexto

Vários tipos geram várias URLs, cada uma com páginas; o `Pipeline.run` tratava as URLs como lista simples. A D74 diz que "falha encerra" vale para a paginação.

## Decisão

Uma run tem uma busca por tipo pedido (sem tipos, a categoria inteira). Dentro de uma busca, a falha de uma página encerra aquela busca; as outras continuam. Com `--url`, as URLs são usadas como estão, sem paginação, e `--params` só alimenta os filtros (D54). Sem `--url`, as URLs vêm de `--params`.

## Consequências

Complementa D54 e D74.

> **Nota (2026-12-12, D120):** `search.expand` aceita lista de parâmetros; as buscas são o produto das listas.
