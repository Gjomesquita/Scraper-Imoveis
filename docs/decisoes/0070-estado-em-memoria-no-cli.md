# D70: Estado de saúde em memória por processo na S5a

- Data: 2026-12-07
- Estado: Decidido

## Contexto

Pergunta 7 do S2 (`--state-file`), não coberta pela D35. Sem estado persistido, disjuntor, orçamento por hora e cache do robots.txt não valem de uma execução do CLI para outra.

## Decisão

Na S5a o engine usa um `HealthStore` em memória (interface do S2) e não há `--state-file`. As estatísticas dizem que o estado é só do processo. O estado entre processos vem com o SQLite da plataforma (S6), implementando a mesma interface.

## Consequências

`max_requests_per_hour` só limita dentro de uma execução longa do CLI.

> **Nota (2026-12-11):** a implementação sobre SQLite ficou para a S7 (D103) e está definida na D106.
