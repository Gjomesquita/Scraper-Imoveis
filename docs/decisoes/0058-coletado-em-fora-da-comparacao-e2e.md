# D58: O teste ponta a ponta do CLI ignora `coletado_em`

- Data: 2026-12-07
- Estado: Decidido

## Contexto

O CLI usa o relógio real, então `coletado_em` muda a cada execução. A alternativa seria uma opção de relógio só para testes.

## Decisão

O teste de ponta a ponta compara a saída do CLI com o `expected_imoveis.jsonl` campo a campo, menos `coletado_em`, e confere só que ele é uma data ISO UTC válida. O relógio fixo continua coberto pelos goldens do pipeline.

## Consequências

O CLI não ganha opção de relógio.
