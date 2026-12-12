# D117: Ajustes e lacunas do front (S9)

- Data: 2026-12-12
- Estado: Decidido

## Contexto

A implementação de D115 e D116 e um teste no navegador encontraram defeitos e casos que os docs não cobriam.

## Decisão

1. **Campo de UF:** teclar Enter escolhe a opção filtrada, e o aviso "Obrigatório" some assim que a UF é escolhida.
2. **Filtro de preço da lista:** na compra usa o preço de venda; no aluguel usa o **total mensal** (aluguel, condomínio e IPTU) quando houver, e o aluguel quando não houver.
3. **Nomes de cidade:** um teste local compara os nomes de cidade das fixtures reduzidas da OLX com a tabela de municípios do front. Sem requisição à OLX.
4. **Aceito como implementado:**
   - frequência padrão de 6 h e hora padrão 08:00;
   - fontes e opções do monitoramento fora da tela (valem os padrões do servidor);
   - "executar agora" avisa o início e relê a lista, sem acompanhar a verificação;
   - a tabela de municípios entra no precache;
   - o aviso do `vite-plugin-pwa` sob o Vite 8 é inofensivo;
   - a pasta da tabela é `web/src/geo/dados` (a regra `data/` do `.gitignore` da raiz esconderia `data`);
   - um 401 apaga o token do `localStorage` e volta ao `TokenGate`.
5. **Exceção à D2 no MVP:** a lista de ofertas tem rótulos e colunas de imóveis fixos no front. Rever quando entrar uma segunda vertical.

## Consequências

- Complementa D2, D20, D115 e D116.

> **Nota (2026-12-12):** o item 1 foi estendido aos seletores de cidade ("Cidade" e "Cidade de referência"): Enter escolhe a primeira cidade filtrada. O filtro de preço da lista ganhou a ajuda "No aluguel, compara o total mensal" (item 2).
