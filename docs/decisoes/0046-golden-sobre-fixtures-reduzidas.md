# D46: o golden é a saída do engine sobre as fixtures reduzidas

- Data: 2026-12-07
- Estado: Decidido

## Contexto

O S4 pedia reproduzir "byte a byte" as saídas de `poc2/out`, geradas sobre o HTML bruto. A D41 trocou o HTML bruto por fixtures reduzidas e anonimizadas (ids, fotos e campos mudam).

## Decisão

O `expected.jsonl` de cada fixture é a saída do engine sobre a **fixture reduzida**. A equivalência com o protótipo é verificada uma vez, fora do CI: o `poc2.py` roda sobre as mesmas fixtures reduzidas e a saída é comparada campo a campo com a do engine. O resultado fica registrado.

## Consequências

- O golden não depende do HTML bruto, que fica fora do git.
- `UPDATE_GOLDEN=1` regrava os esperados; o diff deve ser revisado.
