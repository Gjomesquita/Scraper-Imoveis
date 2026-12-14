# D67: O engine informa `stop_reason`; a plataforma decide o status da verificação

- Data: 2026-12-07
- Estado: Decidido

## Contexto

A migração (`0001_inicial.sql`, comentário de `verificacao`) e o dicionário (4.2) chamam de `parcial` a verificação que parou por `max_pages`; o S3 (`04`, sumiço com N=3) e o S2 tratam `max_pages` baixo como normal. Com a regra do DDL nenhuma busca grande seria `ok`.

## Decisão

O engine emite `stop_reason` (`completed`, `max_pages`, `budget`, `error`, `breaker`) sem mudar o desfecho por causa de `max_pages`. O mapeamento de `outcome` e `stop_reason` para `verificacao.status` é decidido na S6.

## Consequências

Nota no dicionário e na migração apontando para esta decisão. O efeito prático aparece na S5b, com paginação.
