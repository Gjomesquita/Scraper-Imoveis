# D57: Na S4 o CLI só busca URLs `file://`

- Data: 2026-12-07
- Estado: Decidido

## Contexto

O fetch real (`curl_cffi`, espaçamento, disjuntor) é da S5. O `05` previa testar o CLI "via `--fetcher fake` ou variável de teste", o que criaria uma opção só para testes.

## Decisão

O engine ganha um `ArquivoFetcher`, que atende URLs `file://` lendo o arquivo local (status 200; arquivo ausente vira 404). Na S4 o CLI usa só ele: URL `http(s)` é erro de uso, código 2, com a mensagem de que o fetch real chega na S5.

## Consequências

Na S5 o CLI escolhe o fetcher pelo esquema da URL (`file://` continua valendo para depuração com páginas salvas).
