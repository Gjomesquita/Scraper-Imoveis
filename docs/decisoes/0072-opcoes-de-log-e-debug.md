# D72: Opção `--log-level`; `--max-pages` e `--debug-html` na S5b

- Data: 2026-12-07
- Estado: Decidido

## Contexto

Nenhum doc decidia nível de log; `--max-pages` e `--debug-html` vinham do `05` (2.6). O PRD pede HTML de debug só sob flag.

## Decisão

A S5a acrescenta `--log-level` (padrão `INFO`). `--max-pages` e `--debug-html` entram com a paginação, na S5b.

## Consequências

Complementa a D54.
