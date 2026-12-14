# D65: Blocos `fetch` e `expect` da spec (S5a)

- Data: 2026-12-07
- Estado: Decidido

## Contexto

O S1 (`02`, seção da spec) e o S2 (`03`, seção 7) propõem formatos diferentes, com nomes repetidos (`expect`, `pagination`) e o total declarado em três lugares; o código já tem `extract.total_key` e `extract.page_size_key`.

## Decisão

- `fetch` segue o S2 (`03`, seção 7): `impersonate`, `timeout_s`, `rate_limit`, `retry`, `breaker`, `guards` (marcadores de bloqueio, hosts e prefixos de caminho permitidos, `min_bytes`), com padrões no engine; a spec só sobrescreve.
- O total e o tamanho da página continuam **só** em `extract.total_key` e `extract.page_size_key`.
- `expect` guarda os limites de conteúdo do S2: `min_items`, `min_valid_ratio` (padrão 0,5, S2-5), `on_empty`.
- `pagination` e as condições de página certa do S1 (`category_code_equals`, `canonical_starts_with`) ficam para a S5b.

## Consequências

Valores e termos de uma fonte (hosts, `/imoveis/`, marcadores) só existem na spec; o engine continua agnóstico.
