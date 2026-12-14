# D95: Ajustes da S5c que os docs não cobriam

- Data: 2026-12-11
- Estado: Decidido

## Contexto

A implementação de D87 a D93 deixou casos sem regra explícita.

## Decisão

1. No detector de ubíquos (D89), buscas com o mesmo conjunto de ids contam como uma só (já avisadas por `identical_result_set`), e a página que encerrou a busca por `pagination_ignored` não entra na conta de posição.
2. O aviso `itens_ubiquos` conta ids; a lista vai na chave `itens_ubiquos` das estatísticas.
3. Busca parada por `pageIndex` diferente (D91) termina com `stop_reason` `completed`.
4. A conferência de prefixo (D88) não roda quando a finalidade é nula (comércio, categoria desconhecida); a exclusão da spec (D87) cobre esse caso.
5. Na categoria 1100, item sem tipo não é descartado; com tipo diferente de `terreno` (inclusive `outro`), é `tipo_conflitante`.
6. O operador `exists` da exclusão segue o `require`: valor vazio conta como ausente.
7. Complementa a D46: o golden roda cada fixture como página de uma busca, na URL do `page.meta.json` (quando há), para exercitar canônico e `pageIndex`; fixtures de caso sem URL usam uma URL sintética do host da spec.
8. `last_verified` da spec da OLX passa a 2026-12-10, data da verificação ao vivo.
9. As fixtures somam cerca de 510 KB, acima da estimativa de 300 KB da D41; o limite por arquivo (120 KB) continua valendo.

## Consequências

Complementa D41, D46, D87, D88, D89 e D91.
