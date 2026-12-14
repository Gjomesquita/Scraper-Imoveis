# D110: Lacunas da implementação da S7

- Data: 2026-12-11
- Estado: Decidido

## Contexto

A implementação de D106 a D109 encontrou casos que os docs não cobriam.

## Decisão

1. **Execução sem `store`.** `executar_monitoramento` usa por padrão o `HealthStore` em SQLite sobre a mesma conexão. Com o store em memória, a execução manual não gravaria `requisicao_log` (D109 item 4).
2. **Orçamento por hora em memória.** A contagem de requisições da última hora fica só no processo e zera ao reiniciar. Contar pelo `requisicao_log` (via `fonte.dominio_id`) fica para depois, se fizer falta.
3. **Disparo atrasado na subida.** Os jobs não persistem entre reinícios. Ao criar o job, o agendador calcula o último disparo previsto; se ele foi há menos de 3600 s e nenhuma verificação do monitoramento começou depois dele, o job roda logo. Um monitoramento de intervalo recém-criado roda logo, porque o primeiro ponto é `criado_em`.
4. **Execução manual de monitoramento arquivado é recusada** (`MonitoramentoArquivadoError`). A de pausado continua permitida (D108 item 3).
5. **Detalhes do processo e do comando:**
   - disparo agendado com o mesmo monitoramento já rodando é ignorado, sem fila e sem gravação;
   - `agendador` com `IMOVEIS_SCHEDULER_ENABLED=false` sai com código 0;
   - banco fora da última migração: `agendador` recusa e pede `migrar`;
   - `sincronizar` sem argumentos sincroniza todas as verticais instaladas;
   - códigos de saída do comando: 0 ok, 1 erro, 2 uso inválido;
   - `Config` lê só o ambiente do processo, não o arquivo `.env`;
   - no encerramento, uma run em andamento é cancelada e a verificação fica órfã, fechada como `falha` na próxima subida (D107 item 6);
   - depois de um reinício, um disjuntor `meio_aberto` libera uma nova sonda (`sondando` é só da memória, D106 item 3);
   - `ultimo_tipo` de `fonte_saude` mantém o valor anterior quando a run não fez requisição.

## Consequências

- Complementa D106 a D109.
