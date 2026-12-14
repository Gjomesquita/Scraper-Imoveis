# D53: Códigos de saída do CLI seguem o S2 (D35)

- Data: 2026-12-07
- Estado: Decidido

## Contexto

Os docs se contradiziam. `analise-e-planejamento-inicial.md` (item 7) e `05-estudo-portar-e-monorepo.md` (seção 2.6) definem 0 ok, 1 falha total e 2 parcial. O estudo S2 (`03-estudo-espacamento-e-falhas.md`, S2-8 e seção 5.3), confirmado em bloco pela D35, define o contrário.

## Decisão

Vale o S2 e a D35:

| Código | Quando |
| --- | --- |
| 0 | `ok` ou `ok_empty_verified` |
| 1 | `partial`: há itens, mas houve erro em alguma página |
| 2 | `failed`, `skipped_*`, spec inválida ou nenhum dado utilizável |

## Consequências

`05` e `analise` ganham nota apontando para esta decisão; o texto histórico não é reescrito.
