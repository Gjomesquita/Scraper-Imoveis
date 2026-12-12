# D114: Ajustes do servidor para o front (S9)

- Data: 2026-12-12
- Estado: Decidido

## Contexto

A conferência da S9 achou lacunas no servidor: o CORS não libera `PUT` (usado por favorito e exclusão, D113); a lista de ofertas não traz campos que o front exibe nem a UF usada na distância; o JSON Schema do `ParamsImoveis` não basta para gerar o formulário (UF sem lista, `tipos` com valores recusados, regra "terreno só com venda" ausente, títulos automáticos em inglês, centavos sem indicação); e o `/openapi.json` fica atrás do token (D113), o que complica gerar os tipos do front.

## Decisão

1. **CORS** libera também `PUT`.
2. **Lista de ofertas** passa a trazer `uf`, `tipo_imovel`, `area_m2`, `quartos`, `banheiros` e `vagas` (colunas da `oferta`). Não há coordenadas no banco: a distância é calculada no front pela cidade e UF da oferta contra `referencia_cidade`/`referencia_uf` do monitoramento, com a tabela de municípios (D115).
3. **Dicas de interface (`x-ui`) moram no modelo de parâmetros da vertical** (`json_schema_extra`), no servidor; o front continua agnóstico (D2). Para imóveis:
   - rótulos em português;
   - lista das 27 UFs em `uf`;
   - lista efetiva de `tipos` (só os aceitos);
   - unidade `centavos` nos campos `*_cent` (o front recebe reais);
   - widget de município para `cidade`;
   - a regra "terreno só com venda" como dica.
   
   O servidor continua validando; o front mostra a mensagem do 422.
4. **OpenAPI para os tipos do front** é gerado por script, direto de `create_app` com uma configuração fictícia, sem servidor e sem token. O `openapi.json` gerado fica versionado em `web/`, e o CI acusa desvio.

## Consequências

- A S9 toca `platform/`, `verticals/imoveis/` e `scripts/`, além de `web/`.
- Complementa D2, D77, D92, D112 e D113.
