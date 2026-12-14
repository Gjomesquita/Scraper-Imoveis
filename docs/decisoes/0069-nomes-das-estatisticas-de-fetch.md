# D69: Nomes das estatísticas de fetch seguem o DDL

- Data: 2026-12-07
- Estado: Decidido

## Contexto

O S2 (`03`, 5.3) usa nomes em inglês; a migração já tem `requisicao_log` e `fonte_saude` com nomes em português. A D63 deu só o princípio.

## Decisão

Por requisição: `status_http` (nulo em erro de rede), `tipo`, `duracao_ms`, `bytes`, `tentativa`, `espera_s`, `multiplicador`. Disjuntor: `estado` com `fechado`, `aberto`, `meio_aberto`, `falhas`, `aberturas`, `aberto_ate`. Valores de `tipo` (os Kinds), de `outcome` e de `stop_reason` ficam em inglês, como já estão.

## Consequências

Complementa a D63; é o contrato com `verificacao.estatisticas_json` da S6. `PageResult.status` passa a aceitar nulo.
