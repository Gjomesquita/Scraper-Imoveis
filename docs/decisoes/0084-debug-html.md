# D84: `--debug-html` exige pasta explícita

- Data: 2026-12-07
- Estado: Decidido

## Contexto

O PRD pede HTML de debug só sob flag. O HTML bruto tem dados de terceiros (nome de vendedor) e fica fora do git (D41).

## Decisão

`--debug-html <pasta>` grava o HTML de cada página buscada na pasta dada, que é obrigatória. O CLI avisa no log se a pasta não estiver ignorada pelo git.

## Consequências

Complementa D72.
