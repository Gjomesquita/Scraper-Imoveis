# D49: o schema da vertical é validado pelo engine

- Data: 2026-12-07
- Estado: Decidido

## Contexto

A vertical precisa declarar seus campos (tipos, enums, nulos) para que a saída seja conferida e, mais tarde, para que a plataforma monte formulários e colunas. A validação poderia ficar na vertical ou no engine.

## Decisão

O modelo `VerticalSpec` e a validação do item contra ele ficam no **engine**, como mecanismo genérico (tipos `str`, `int`, `centavos`, `float`, `bool`, `data_iso`, `enum`). A vertical só declara os campos em `vertical.yaml`. Item fora do schema não é descartado: conta em `RunResult.erros_schema`.

## Consequências

- O engine continua sem conhecer imóveis; a vertical de brinquedo também tem `vertical.yaml`.
- O engine ganha um ponto de extensão de pós-processamento (`Descartar`, `ContextoPos`), por onde a vertical aplica as regras dela.
