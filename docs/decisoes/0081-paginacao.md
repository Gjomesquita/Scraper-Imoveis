# D81: Paginação por parâmetro de página

- Data: 2026-12-07
- Estado: Decidido

## Contexto

O S1 propôs `max_pages: 100` (teto do paginador da OLX); o orçamento por execução é 12 (D35). A condição "todos os ids já conhecidos" depende do banco.

## Decisão

Bloco `pagination` na spec: `param`, `start`, `max_pages` (padrão 3; `--max-pages` no CLI). Para a busca quando a página vem vazia, quando chega à última página pelo total (`ceil(total / page_size)`) ou em `max_pages`. "Ids já conhecidos" fica para a S6. Na carga, aviso se buscas × `max_pages` passar de 75% de `max_requests_per_run` (S2, 4.4).

## Consequências

Complementa D72. O `stop_reason` da D67 informa o motivo.
