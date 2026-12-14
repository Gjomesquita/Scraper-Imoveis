# D61: `--params` aceita `@arquivo.json`

- Data: 2026-12-07
- Estado: Decidido

## Contexto

A D54 previa `--params <json|->`; o `05` previa um arquivo JSON.

## Decisão

`--params` aceita texto JSON, `-` (stdin) ou `@caminho` (lê o objeto do arquivo, UTF-8). Arquivo ilegível é erro de uso (código 2).

## Consequências

Complementa a D54.
