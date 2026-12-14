# D68: `file://` fica fora do espaçamento, disjuntor, orçamento e robots

- Data: 2026-12-07
- Estado: Decidido

## Contexto

A D57 manteve `file://` para depuração. Se passasse pela fachada do S2, cada página esperaria 7 a 11 s e o `min_bytes` de 200 KB marcaria todas as fixtures reduzidas como `payload_missing`.

## Decisão

URL `file://` não passa por espaçamento, disjuntor, orçamento nem robots.txt, e não aplica `min_bytes` nem `allowed_hosts`/`allowed_path_prefixes`; passa pela classificação de conteúdo (marcadores de bloqueio, `expect`). Na S5a o CLI escolhe o fetcher pelo esquema da URL.

## Consequências

Complementa a D57. Paginação com `file://` não existe.
