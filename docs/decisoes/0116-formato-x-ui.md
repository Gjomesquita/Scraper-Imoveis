# D116: Formato das dicas de interface (`x-ui`) no schema da vertical

- Data: 2026-12-12
- Estado: Decidido

## Contexto

A D114 (item 3) pôs as dicas de interface no modelo de parâmetros da vertical, mas não fixou o formato. O front (S9) gera o formulário a partir do schema sem conhecer a vertical (D2), então o formato é um contrato entre as verticais e o front.

## Decisão

1. **Rótulos** vão no `title` padrão do JSON Schema, no modelo e em cada propriedade.
2. **`x-ui`** é um objeto opcional em cada propriedade, com chaves opcionais:
   - **`opcoes`:** lista de `{"valor": ..., "rotulo": str}` na ordem de exibição, com `"so_com": {propriedade: valor}` opcional. Prevalece sobre o `enum` do schema na interface. Em propriedade `array`, a escolha é múltipla; nas demais, simples. Uma opção com `so_com` só vale quando cada propriedade citada tem o valor dado.
   - **`unidade`:** por ora só `"centavos"`. O valor é inteiro em centavos; a interface mostra e recebe reais e envia `reais × 100`.
   - **`widget`:** por ora só `"municipio"`, com `uf_campo` apontando a propriedade da UF. É a escolha de um município do Brasil filtrada por essa UF. Sem `widget`, o front escolhe o campo pelo tipo do schema e por `opcoes`.
3. **As opções saem das mesmas constantes da validação** (para imóveis: `TIPOS_ACEITOS`, `FINALIDADE_DO_TIPO`, `UFS`), para não divergirem dela. O servidor continua validando; o front mostra a mensagem do 422.
4. **Escolhas para imóveis:** `venda` aparece como "Compra" (D77); UFs exibidas pela sigla; `bairros` é lista de texto livre; `area_min_m2` sem `unidade` (o m² fica no título); sem faixa de preço combinada.
5. A rota `/verticais/{slug}/schema` continua tipada como objeto livre no OpenAPI; o front mantém um tipo próprio para este formato.
6. Chave nova em `x-ui` exige decisão nova e suporte no front.

## Consequências

- Uma vertical nova reaproveita o formulário do front só com essas chaves.
- Complementa D2, D77, D92, D114 e D115.

> **Nota (2026-12-12, D120):** o widget `municipio` em lista de objetos `{uf, nome}`, sem `uf_campo`, é a escolha múltipla de municípios de qualquer UF.
