# D111: Processo da API, execução manual e busca avulsa (S8)

- Data: 2026-12-12
- Estado: Decidido

## Contexto

O `05` põe o agendador dentro do processo da API (`serve` com um worker, "o scheduler vive no processo"); a D107 e a D108 o tornaram um comando à parte, e a API "só escreve no banco". Se a API rodasse execuções no próprio processo, teria trava por domínio e espaçamento próprios, sem coordenação com o agendador (D107 item 2). O banco não comporta gravar a busca avulsa: `verificacao.origem` só aceita `agendada` e `manual`, e toda verificação exige um monitoramento.

## Decisão

1. **`servir` hospeda o `Agendador`** no mesmo laço de eventos quando `IMOVEIS_SCHEDULER_ENABLED=true`. O comando `agendador` sozinho continua existindo para rodar sem API. Vale a D107: **um só processo com o agendador ligado por banco**.
2. **Reconciliação logo após cada escrita da API.** Quando o agendador está no mesmo processo, toda rota que cria, altera ou apaga monitoramento chama a reconciliação dos jobs ao terminar a escrita, como o Busca-rodas faz ao reagendar. A releitura a cada 60 s (D108 item 5) continua, para escritas de outros processos.
3. **Execução manual pela API** (`POST /monitoramentos/{id}/executar`): responde **202** e roda em segundo plano no mesmo laço (`Agendador.executar_manual`); o front acompanha pelas verificações. Responde **409** se o monitoramento já está rodando ou está arquivado (D107 item 3, D110 item 4), e **503** se o agendador não está ligado neste processo.
4. **Busca avulsa** (`POST /busca`): síncrona, devolve os itens da vertical. Não grava ofertas nem verificação; grava só a saúde e o `requisicao_log` pelo `HealthStore` compartilhado do agendador. Roda no laço do agendador e responde **503** se ele não está ligado neste processo.

## Consequências

- Com `IMOVEIS_SCHEDULER_ENABLED=false`, a API serve leitura e CRUD, mas não executa nada; o processo `agendador` pega as escritas em até 60 s.
- Rodar `servir` com o agendador ligado e `agendador` no mesmo banco não é suportado (D107).
- Substitui, para a S8, o "scheduler vive no processo" do `05` e ajusta a D108 item 5 (a releitura de 60 s passa a ser a rede de segurança).
- Complementa D9, D11, D107, D108 e D110.
