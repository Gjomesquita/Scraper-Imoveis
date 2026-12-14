# D96: `expand_paths`, lista vazia e guardas na carga da spec

- Data: 2026-12-11
- Estado: Decidido

## Contexto

A D94 criou o caminho próprio por valor do parâmetro de `expand`, sem nomear a chave. A implementação deixou dois casos sem regra: lista de segmentos vazia (geraria só a `base_url`, o Brasil inteiro) e caminho próprio fora dos `allowed_path_prefixes`, coberto só por testes.

## Decisão

Complementa a D94:

1. A chave do bloco `search` chama-se **`expand_paths`**, no formato `{parametro: {valor: [segmentos]}}`.
2. Lista de segmentos vazia em `expand_paths` é erro na carga da spec.
3. Na carga, se um caminho (`path` ou próprio) tem os primeiros segmentos todos literais e o caminho resultante, sob a `base_url`, não começa por nenhum `allowed_path_prefixes` declarado, a spec é recusada (`SpecError`). Sem `allowed_path_prefixes`, nada é conferido.

## Consequências

Uma spec que monta URLs fora dos guardas falha ao carregar, e não só na primeira busca.
