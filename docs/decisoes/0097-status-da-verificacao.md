# D97: Mapeamento do desfecho da run para `verificacao.status`

- Data: 2026-12-11
- Estado: Decidido

## Contexto

A D67 deixou para a S6 o mapeamento de `outcome` e `stop_reason` para `verificacao.status`. A migração e o dicionário chamavam de `parcial` a verificação que parou em `max_pages`, mas o S3 (sumiço com N=3) conta com `max_pages` baixo como normal; como o `baseline` dura até a primeira `ok`, com `max_pages` 3 o monitoramento nunca sairia do baseline.

## Decisão

`ok`, `ok_empty_verified` e `ok_empty_filtered` viram `ok`, com `stop_reason` `completed` ou `max_pages` guardado em `estatisticas_json`; `partial` vira `parcial`; `failed` vira `falha`; `skipped_breaker` e `skipped_budget` viram `pulada`. Em monitoramento com várias fontes, o status é o pior entre elas (D38).

## Consequências

Substitui a regra "parcial = parou em max_pages" da migração (`0001_inicial.sql`) e do dicionário (4.3); as notas desses dois arquivos passam a apontar para esta decisão. Complementa D56, D59, D66 e D67.
