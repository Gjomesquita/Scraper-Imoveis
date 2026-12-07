# D74: Regras de fetch que os docs não cobriam (S5a)

- Data: 2026-12-07
- Estado: Decidido

## Contexto

Ao implementar a S5a surgiram casos que D65 a D73 e o estudo S2 não definiam.

## Decisão

1. **Hosts aceitos:** sem `fetch.guards.allowed_hosts`, só o host da `base_url`. URL `http(s)` fora dos hosts aceitos é erro de uso (código 2) antes de qualquer requisição; o mesmo conjunto define o redirect inesperado.
2. **Domínio do espaçamento:** host exato (como `dominio.host` na migração), não o host registrável do S2.
3. **Lista de URLs (D54):** a falha de uma página não interrompe as seguintes; só disjuntor, orçamento, robots indisponível e pausa longa param a run. A regra "falha encerra" do S2 (4.5) vale para a paginação (S5b).
4. **`skipped_breaker` e `skipped_budget`** só quando nenhuma página foi buscada; no meio da run, viram `partial` ou `failed` com o `stop_reason`.
5. **`min_valid_ratio`:** a página abaixo do limite é `layout_broken`, mas os itens válidos são mantidos (run `partial`, D60); página vazia sem total 0 declarado também é `layout_broken` e conta no disjuntor (S2, seção 6).

## Consequências

Complementa D57, D66 e D68.
