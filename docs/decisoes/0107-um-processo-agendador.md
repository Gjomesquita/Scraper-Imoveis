# D107: Um processo agendador e um laço de eventos

- Data: 2026-12-11
- Estado: Decidido

## Contexto

O `HealthStore` usa `asyncio.Lock` por domínio e faz ler-mudar-salvar. Com várias threads, cada uma com seu `asyncio.run`, ou com vários processos, essas travas não serializam nada, e seria preciso operação atômica no banco e trava com prazo. O S2 (seção 4.5) já tinha decidido que vários processos não se coordenam no MVP. A issue 25 do `05` pede que duas execuções respeitem o espaçamento.

## Decisão

1. **Um processo agendador por banco**, ligado por `IMOVEIS_SCHEDULER_ENABLED`. Todos os jobs rodam **no mesmo laço** (`AsyncIOScheduler` chamando `executar_monitoramento_async`). Dentro de um laço, a trava por domínio serializa de verdade e ler-mudar-salvar sem `await` no meio é atômico.
2. **Sem coordenação entre processos no MVP**, como no S2 (4.5). O CLI do engine nunca usa o banco. O critério da issue 25 passa a ser: duas execuções no mesmo processo respeitam o espaçamento.
3. **Trava por monitoramento** dentro do processo: uma execução manual enquanto o mesmo monitoramento roda é recusada.
4. `presenca.ultima_verificacao_id` só avança (`MAX` entre o valor gravado e o novo).
5. As fontes de um monitoramento rodam em sequência; monitoramentos diferentes rodam em paralelo, limitados pela trava por domínio.
6. `encerrar_verificacoes_orfas` roda só na subida do processo agendador.

## Consequências

- Rodar dois agendadores no mesmo banco não é suportado; o espaçamento entre eles não é garantido.
- A frase da fatia 7 do `05`, "falha de uma fonte não afeta as outras", vale entre monitoramentos; dentro de um monitoramento continua valendo a D105, item 4.
- Complementa D105 e D106.
