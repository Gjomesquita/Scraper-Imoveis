# D59: Zero itens por filtro da vertical é zero legítimo

- Data: 2026-12-07
- Estado: Decidido

## Contexto

Pela D56, zero itens sem total 0 declarado é `failed`. Mas quando o filtro de cidade, bairro ou finalidade (D20, D50) descarta todos os itens de uma página que veio inteira, a busca funcionou: só não havia nada que atendesse ao filtro.

## Decisão

Complementa a D56: novo desfecho **`ok_empty_filtered`** (código 0, D53) quando há zero itens, nenhum erro e houve descartes por pós-processador (`pos:<motivo>`). A ordem de avaliação é: há itens (`ok`/`partial`); há erro (`failed`); total declarado 0 (`ok_empty_verified`); descartes `pos:` (`ok_empty_filtered`); senão `failed`.

## Consequências

Os descartes continuam contados nas estatísticas. Para a regra de sumiço (S2-6) da plataforma, `ok_empty_filtered` é execução bem-sucedida.
