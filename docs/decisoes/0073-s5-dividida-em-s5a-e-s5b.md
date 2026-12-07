# D73: Fatia S5 dividida em S5a e S5b

- Data: 2026-12-07
- Estado: Decidido

## Contexto

A fatia 5 do `05` junta o fetch com boas maneiras (bem definido pelo S2 e pela D35) e a paginação com URL a partir de parâmetros (depende do modelo de parâmetros da vertical, C13, e de requisições reais para terrenos e comércio).

## Decisão

**S5a:** `CurlCffiFetcher` (`curl_cffi` fixado, perfil `chrome110`), classificação de falhas, retry, espaçamento por domínio, disjuntor por fonte, orçamento, robots, `expect`, desfechos `skipped_*`, sobre a lista de URLs da D54. **S5b:** construtor de URL a partir de `--params`, paginação, identidade do item entre páginas, `--max-pages`, `--debug-html`.

## Consequências

A verificação ao vivo autorizada (`-m live`) e as requisições R1 a R7 do S1 ficam para quando a S5b estiver pronta.
