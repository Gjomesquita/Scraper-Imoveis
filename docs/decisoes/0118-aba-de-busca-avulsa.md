# D118: Aba de busca avulsa no front (S9)

- Data: 2026-12-12
- Estado: Decidido

## Contexto

A D115 (item 1) deixou a busca avulsa para depois, mas a rota `POST /busca` já existe (D111 item 4) e o formulário gerado do schema e a lista de ofertas já estão prontos no front.

## Decisão

1. O front ganha uma aba **Busca avulsa**: o mesmo formulário gerado do schema da vertical (D116), com cidade de referência opcional para a distância, e o resultado na mesma apresentação da lista de ofertas (cor de distância, filtros de UF, distância e preço).
2. O resultado é efêmero: não grava nada e não tem favorito nem exclusão (não há monitoramento). Os itens vêm no formato da vertical (D51, D52); o front os adapta à apresentação da lista.
3. Mostra o desfecho de cada fonte (`outcome`, `stop_reason`, quantidade de itens). Os erros 409, 422 e 503 aparecem como mensagem; o 503 explica que a busca precisa do agendador ligado no processo (D111).
4. Enquanto a busca roda (síncrona, pode levar segundos), a tela mostra que está buscando e impede um segundo envio.
5. Cada busca faz requisições reais à fonte quando o agendador está ligado; o front não faz nada além de chamar a rota.

## Consequências

- Substitui, para a busca avulsa, o "fica para depois" da D115 item 1.
- Complementa D111, D115, D116 e D117.
