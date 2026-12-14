# D100: Mapeamento do item da vertical para `anuncio` e `oferta`

- Data: 2026-12-11
- Estado: Decidido

## Contexto

O item de imóveis usa os nomes das colunas (D52) e traz `atributos` aninhado (D51). A plataforma não pode importar `scraper_imoveis` (D55), e o `repo.py` do S3 está desatualizado em relação ao item. A D51 deixou a separação para a S6.

## Decisão

1. Na S6 a `oferta` é tipada para imóveis (C8 do S3); o teste de agnosticismo da plataforma fica para a segunda vertical (D34).
2. A plataforma mantém `atributos` aninhado no item e faz o mapeamento: campos do nível de cima e de `atributos` que têm coluna vão para a coluna; o resto de `atributos` (sem valor nulo) vai para `atributos_json` (D39).
3. `total_mensal_cent` e `total_completo` são colunas geradas pelo banco: o campo do item é ignorado. Booleanos viram 0/1; o slug de `tipo_imovel` é resolvido na tabela `tipo_imovel`.
4. Cada item é validado contra as restrições da tabela antes de gravar; o item que as viola é descartado e contado nas estatísticas (`itens_invalidos`), sem derrubar a verificação.
5. `coletado_em` do item alimenta `primeira_vez`, `ultimo_visto`, `vigente_desde` e `visto_ate`.
6. Duplicata do mesmo anúncio na verificação: a primeira vence (D82).

## Consequências

Complementa D51 e D52; fecha a pendência de D52 sobre achatar `atributos`.
