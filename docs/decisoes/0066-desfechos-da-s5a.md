# D66: Desfechos com orçamento, disjuntor e regra dos 50%

- Data: 2026-12-07
- Estado: Decidido

## Contexto

O S2 (`03`, seções 4.4 e 5.3) define `skipped_*`, orçamento por execução e por hora e avisos com código 1; a D53 restringiu o código 1 a erro de página.

## Decisão

- Estourar `max_requests_per_run` interrompe a run: `partial` se já há itens, senão `failed`.
- Estourar `max_requests_per_hour`: `skipped_budget` (código 2, não conta no disjuntor).
- Disjuntor aberto: `skipped_breaker` (código 2).
- Menos itens válidos que `expect.min_valid_ratio` (S2-5) é erro de página do tipo `layout_broken` (conta no disjuntor), e segue a D60.
- Avisos do S2 (`below_min`, `identical_result_set`, `pagination_ignored`) entram nas estatísticas e **não** mudam o código de saída da D53.

## Consequências

Complementa D53, D56, D59 e D60.
