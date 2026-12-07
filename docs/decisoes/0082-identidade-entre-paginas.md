# D82: Identidade do item na run e páginas repetidas

- Data: 2026-12-07
- Estado: Decidido

## Contexto

O S1 (`02`, 3.4) manda deduplicar por `listId` entre páginas (janela deslizante); o S2 prevê os avisos `pagination_ignored` e `identical_result_set`. A spec não dizia qual campo é a identidade.

## Decisão

A spec declara `identity: <campo>` (na OLX, `codigo_na_fonte`). A run descarta repetidos e conta `duplicados`. Página em que todos os ids já foram vistos encerra a busca com o aviso `pagination_ignored`. Duas buscas com o mesmo conjunto de ids geram o aviso `identical_result_set`. Avisos não mudam o código de saída (D66).

## Consequências

Item sem identidade continua descartado pelo `require` do extrator.
