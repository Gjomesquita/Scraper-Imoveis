# D108: Semântica do agendamento, retenção e comando da plataforma (S7)

- Data: 2026-12-11
- Estado: Decidido

## Contexto

O PRD e o `05` pedem agendamento com APScheduler, mas não fixam gatilho, atrasos, estados, reconciliação com a API (S8), horário da retenção, configuração nem comando de linha.

## Decisão

1. **Gatilho.** Frequência de 1440 minutos: gatilho diário em `hora_diario_min`, em UTC (D38). Outras frequências: intervalo ancorado em `criado_em`. `IMOVEIS_TZ` não é usado (o Brasil não tem horário de verão desde 2019).
2. **Atrasos.** `coalesce=True`, `max_instances=1`, `misfire_grace_time=3600`. O que estiver atrasado roda uma vez na subida.
3. **Estado no disparo.** Pausado ou arquivado não roda e não grava nada. A execução manual de um monitoramento pausado é permitida.
4. **Disjuntor aberto** no disparo: a execução segue o caminho normal e a verificação é gravada como `pulada` (D97 e dicionário, `verificacao.status`), sem requisição, sem contar falha e sem mexer na presença. Só monitoramento pausado, arquivado ou sem fonte ativa (D105, item 5) fica sem registro. *Corrigido em 2026-12-11, antes da implementação: a primeira redação dizia que nada era gravado, o que contradizia a D97 e o dicionário.*
5. **Reconciliação.** O agendador relê a tabela `monitoramento` a cada 60 s e cria, troca ou remove jobs. É o contrato com a S8: a API só escreve no banco.
6. **Retenção** diária às 03:00 UTC, seguida de `PRAGMA wal_checkpoint(TRUNCATE)` e `PRAGMA optimize`.
7. **Configuração** por dataclass lendo as variáveis `IMOVEIS_*`, sem Pydantic na plataforma (D104).
8. **Comando** `scraper-platform` com `migrar`, `sincronizar` e `agendador`. `serve` fica para a S8.
9. **Dependência:** `apscheduler>=3.11,<4` na plataforma.
10. **Testes:** a função do job e a reconciliação com fakes; o próximo disparo calculado em datas fixas; `relogio`, `rng` e `store` injetados. Nenhum teste espera o relógio real.

## Consequências

- O APScheduler 4 (API diferente) fica fora até decisão nova.
- Variáveis do `.env.example` sem uso hoje (`IMOVEIS_FETCH_PROFILE`, `IMOVEIS_SPEC_DIRS`) continuam sem uso.
- Complementa D38, D98, D104, D105 e D107.

> **Nota (2026-12-12):** o item 5 ganhou a reconciliação logo após cada escrita da API quando o agendador está no mesmo processo (D111 item 2); o `serve` do item 8 virou `servir` (D112 item 11); a regra "sem Pydantic" do item 7 vale para store e config, não para os modelos da API (D112 item 1).
