# D64: Horário dos logs em UTC com `Z`

- Data: 2026-12-07
- Estado: Decidido

## Contexto

O `JsonFormatter` gravava `ts` em hora local, sem fuso, enquanto as demais datas do projeto são UTC com `Z` (D38).

## Decisão

`ts` passa a ser `AAAA-MM-DDTHH:MM:SS.mmmZ`, em UTC.

## Consequências

Logs de máquinas em fusos diferentes ficam comparáveis.
