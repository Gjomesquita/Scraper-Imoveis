# D60: Erro inesperado de pós-processador conta como `partial`

- Data: 2026-12-07
- Estado: Decidido

## Contexto

A D56 define `partial` como "há itens e houve erro em alguma página". Um pós-processador que levanta exceção inesperada descarta o item e registra em `RunResult.erros`, mas não é erro de página.

## Decisão

Qualquer entrada em `RunResult.erros`, inclusive a de pós-processador, torna a run `partial` (havendo itens) ou `failed` (sem itens).

## Consequências

Um bug numa regra da vertical nunca passa como sucesso silencioso.
