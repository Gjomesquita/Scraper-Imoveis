# D109: `conclui_requisicao` no `HealthStore`

- Data: 2026-12-11
- Estado: Decidido

## Contexto

A D106 (item 6) manda o `HealthStore` da plataforma gravar `requisicao_log` no momento de cada requisição. Mas `registra_requisicao` é chamado antes do fetch, porque alimenta o orçamento por hora, e nesse instante ainda não existem `tipo` e `tentativa` (obrigatórios na tabela), nem `status_http`, `duracao_ms` e `bytes`.

## Decisão

1. O protocolo `HealthStore` ganha `conclui_requisicao(fonte, requisicao)`, que o Guard chama depois de cada tentativa com a `Requisicao` completa.
2. `registra_requisicao(fonte, dominio, em)` continua antes do fetch, só para o orçamento por hora.
3. O `MemoriaHealthStore` não faz nada em `conclui_requisicao`.
4. O store da plataforma insere a linha de `requisicao_log` em `conclui_requisicao`. A gravação de requisições no fim da run (`_grava_requisicoes`) sai, para não duplicar linhas.
5. O instante `em` da `Requisicao` não entra nas estatísticas (nomes de D69 e D75).

## Consequências

- Uma run interrompida no meio deixa no `requisicao_log` as requisições já feitas, o que serve à calibração.
- Complementa D106.
