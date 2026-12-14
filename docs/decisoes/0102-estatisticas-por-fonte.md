# D102: `estatisticas_json` e contadores da verificação com várias fontes

- Data: 2026-12-11
- Estado: Decidido

## Contexto

Um monitoramento pode ter várias fontes (I10), cada uma com seu `RunResult`. Não havia formato para `estatisticas_json` nem regra para os contadores; `itens_filtrados` misturava filtros do usuário com defeitos de dado (D88).

## Decisão

`estatisticas_json` é um objeto `{"fontes": {<slug>: <estatísticas da D63/D69/D75>}, "status_por_fonte": {...}}`. Os contadores de `verificacao` são a soma das fontes: `paginas`, `itens_brutos`; `itens_validos` = itens que chegaram ao fim do pipeline (`len(itens)`); `itens_filtrados` = descartes `pos:` de filtro de busca (cidade, bairro, finalidade, mínimos, preço, tipo); `finalidade_conflitante` e `tipo_conflitante` contam à parte, em `estatisticas_json`, como defeitos de dado.

## Consequências

Complementa D63, D69, D75 e D88; atualiza a definição de `itens_filtrados` no dicionário (4.3).
