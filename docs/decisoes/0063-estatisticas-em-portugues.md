# D63: Estatísticas do CLI em português, com os nomes do `RunResult`

- Data: 2026-12-07
- Estado: Decidido

## Contexto

O S2 (seção 5.3) esboçou as estatísticas com nomes em inglês (`pages`, `items_raw`...). O `RunResult` já usa português.

## Decisão

O CLI emite no stderr, ao fim de cada run, uma linha `{"tipo":"estatisticas", ...}` com `fonte`, `vertical`, `bruto`, `outcome`, `codigo_saida`, `n_paginas`, `paginas`, `itens_brutos`, `itens`, `total_anunciado`, `page_size`, `descartados_por_motivo`, `erros_normalizacao`, `enum_default_por_campo`, `erros_schema` e `erros`. Erro de uso (argumento, spec, vertical, URL) não gera essa linha: só um log `ERROR`, e o código 2.

## Consequências

Os campos da S5 (requisições, disjuntor, pacer, orçamento) entram com os mesmos princípios.
