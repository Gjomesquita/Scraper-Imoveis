# D91: A busca para quando o `pageIndex` devolvido difere do pedido

- Data: 2026-12-10
- Estado: Decidido

## Contexto

Na verificação de 2026-12-10, `?o=101` devolveu 200 com `pageIndex` 100: a OLX limita à página 100 sem avisar.

## Decisão

A spec pode declarar `extract.page_index_key` (na OLX, `pageIndex`). Se o índice devolvido diferir do pedido, a busca para sem aproveitar a página e com o aviso `pagina_diferente_da_pedida`; não é erro.

## Consequências

Complementa D81. Com `max_pages` 3 a situação não ocorre na prática; a regra protege `--max-pages` alto.
