# D122: autenticação opcional na API local

- Data: 2026-12-13
- Estado: Decidido

## Contexto

A D11 adiou o acesso pelo celular, mas pediu autenticação por token desde o início. A D112 (item 2) tornou o `IMOVEIS_API_TOKEN` obrigatório: sem ele, o `servir` não sobe. A D29 e a D115 guardam o token no `localStorage` do navegador.

Enquanto tudo roda só nesta máquina, o token dá trabalho sem proteger muita coisa:

- é preciso gerá-lo, guardá-lo e colá-lo no front;
- o navegador guarda um token separado para cada endereço (`localhost` e `127.0.0.1` contam como endereços diferentes);
- na S11, ele teria de chegar ao contêiner.

O que ele protege hoje é a API contra pedidos vindos de outros sites abertos no navegador: um site malicioso que dispare "executar agora" ou que leia os dados por uma troca de DNS. Essa proteção pode ser feita de outro jeito.

## Decisão

1. **Nova variável `IMOVEIS_AUTH`**, com os valores `token` (o padrão) e `desligada`. Sem a variável, nada muda em relação à D112.
2. **`desligada` só vale com a API escutando nesta máquina.** Isso quer dizer `IMOVEIS_HOST` em `127.0.0.1`, `::1` ou `localhost`. Com qualquer outro endereço, o `servir` recusa subir e diz o motivo. Assim, o acesso remoto da D11 sempre exige token.
3. **Proteção no lugar do token, quando ele está desligado.** O mesmo filtro que hoje cobra o token passa a:
   - aceitar só o cabeçalho `Host` com `127.0.0.1`, `localhost` ou `[::1]` na porta configurada. Isso barra a troca de DNS: o site do atacante chega com o nome dele no `Host`.
   - quando o pedido traz `Origin`, aceitar só as origens de `IMOVEIS_CORS_ORIGINS`; as demais recebem 403. Isso barra pedidos disparados por outros sites.
   - aceitar pedidos sem `Origin`, como os do `curl` e de scripts. Um programa local já teria acesso ao arquivo do banco de qualquer forma.
4. **O `/health` informa o modo**, com o campo `autenticacao: "token" | "desligada"`. No modo `desligada`, o front pula o `TokenGate` e não manda o cabeçalho `Authorization`. Um 401 continua levando ao `TokenGate`, como manda a D117.
5. **A regra do token só vale no modo `token`.** O token continua obrigatório, com no mínimo 32 caracteres. O `gerar-token` não muda.
6. **Aviso no log** ao subir no modo `desligada`, dizendo que a API está sem token e só aceita pedidos desta máquina.
7. **O OpenAPI muda só no `/health`.** O esquema Bearer segue declarado. O `openapi.json` e o `types.gen.ts` de `web/` mudam só pelo campo `autenticacao` do item 4.
8. **"Trocar API" no lugar de "Sair".** No modo `desligada` não há token a apagar, e o botão "Sair" do painel passa a se chamar "Trocar API" e abre o `TokenGate`. O gate consulta o `/health` da URL digitada: se o modo for `desligada`, não pede token.
9. **`/health` sem resposta ao abrir o app** (API fora do ar ou URL errada): o front age como no modo `token`. Com token salvo, vai ao painel; sem token, vai ao `TokenGate`.

## Consequências

- Esta decisão substitui em parte o item 2 da D112: o token só é obrigatório no modo `token`. A D29 e a parte da D11 sobre autenticação continuam valendo para esse modo, que segue sendo o padrão.
- Arquivos afetados:
  - backend: `config.py`, `api/app.py`, `cli.py` (no `servir`, a recusa sem token passa a depender do modo) e a rota `/health`;
  - testes novos: os dois modos, a recusa fora do loopback, o `Host` e o `Origin` inválidos, e o `/health`;
  - `openapi.json` e `types.gen.ts` de `web/`, gerados de novo (item 7);
  - front: o `TokenGate`, o cliente da API, a raiz do app e o botão do painel.
- **Pendente para a S11:** dentro do contêiner, a API escuta em `0.0.0.0` e a porta é publicada só para `127.0.0.1` da máquina. A regra do item 2 recusaria esse caso. A S11 precisa decidir como tratar o Docker: liberar o modo quando a porta só é publicada para esta máquina, ou servir o front pela própria API.
- Quem ligar o acesso remoto depois (Tailscale, por exemplo) volta ao modo `token`. O item 2 garante isso.
- Complementa D11, D29, D112, D115 e D117.

> **Nota (2026-12-14, D125):** no Docker o token é obrigatório; a pendência da S11 foi resolvida pela D125 item 5.

> **Nota (2026-12-14, D126):** no Docker com porta só local, `desligada` vale com `IMOVEIS_PUBLICACAO_LOCAL`; a origem do próprio app passa a ser aceita no modo `desligada`.
