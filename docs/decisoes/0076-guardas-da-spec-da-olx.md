# D76: Guardas e limites de conteúdo da spec da OLX

- Data: 2026-12-07
- Estado: Decidido

## Contexto

A spec da OLX não tinha `fetch` nem `expect`, então os guardas do S2 (seção 7) não valiam para ela.

## Decisão

A spec da OLX declara `fetch.impersonate: chrome110`, `fetch.guards` (marcadores de bloqueio da PoC-1, `allowed_hosts: [www.olx.com.br]`, `allowed_path_prefixes: [/imoveis/]`, `min_bytes: 200000`) e `expect` (`min_items: 20`, `min_valid_ratio: 0.5`). O resto fica nos padrões do engine, que já seguem a D35.

## Consequências

Os valores não foram calibrados com requisição real; isso fica para a verificação ao vivo autorizada (D73).
