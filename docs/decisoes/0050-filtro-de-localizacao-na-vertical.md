# D50: comparação de cidade e bairro no pós-processador da vertical

- Data: 2026-12-07
- Estado: Decidido

## Contexto

O filtro de cidade e bairro é aplicado depois da extração (D20). Os nomes chegam com variações de acento e de caixa. A D27 previa um plugin `geo_br` no engine.

## Decisão

Na S3 a comparação é feita no pós-processador da vertical de imóveis, com normalização por `unicodedata` (sem acento, `casefold`, espaços colapsados). Item sem cidade (ou sem bairro, quando há filtro de bairro) é descartado e contado. O `geo_br` fica para quando a plataforma precisar de UF e região.

## Consequências

Se outra vertical precisar da mesma comparação, a função sobe para o `geo_br` do engine.

> **Nota (2026-12-13, D121):** com a cidade na URL, o filtro depois da extração vira garantia (descarta os anúncios de cidades próximas que a OLX mistura).
