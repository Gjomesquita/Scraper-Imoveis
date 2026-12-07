# D56: `RunResult` ganha o desfecho (`outcome`) do S2

- Data: 2026-12-07
- Estado: Decidido

## Contexto

O S2 define desfechos (`ok`, `ok_empty_verified`, `partial`, `failed`, `skipped_breaker`, `skipped_budget`) e o código de saída depende deles (D53). O `RunResult` só tinha `ok` (sem erros).

## Decisão

Na S4 o `RunResult` ganha `outcome` com `ok`, `ok_empty_verified` (zero itens e o payload declara total 0), `partial` (há itens e houve erro em alguma página) e `failed` (nenhum item utilizável e houve erro, ou zero itens sem total 0 declarado). Os `skipped_*` entram na S5, com disjuntor e orçamento.

## Consequências

Zero itens sem confirmação do payload nunca é sucesso (S2-5).
