# D125: Empacotamento com Docker (S11)

- Data: 2026-12-14
- Estado: Decidido

## Contexto

A fatia 11 do `05` (seção 5, issue 36) pede `docker compose up` subindo API e web em loopback, com volume nomeado, sobrevivendo a reinício, e um README que leve um usuário novo do zero ao primeiro monitoramento. O esboço do `05` (seção 2.7) tinha dois serviços (API e um servidor estático do front) e já apontava a alternativa de servir o front pelo FastAPI na mesma origem, que evita CORS e conteúdo misto. A D10 diz que o servidor é o PC de casa ou um mini-servidor; a D11 adia o acesso pelo celular. A D107 e a D111 pedem um só processo com o agendador por banco. A D122 deixou para a S11 como o modo `IMOVEIS_AUTH=desligada` fica no Docker, onde a API escuta em `0.0.0.0`. O README da raiz ainda diz que não há código executável.

## Decisão

1. **Uma imagem e um serviço.** A API serve também o front compilado, na mesma origem. Uma variável de ambiente nova aponta a pasta do front; sem ela, a API não serve arquivos (como hoje). Os arquivos do front são abertos (sem token); as rotas da API continuam com a autenticação da D112/D122. O front usa a mesma origem (`config.json` com `apiUrl` vazio, `05` seção 3.4).
2. **Imagem em duas etapas:** Node 22 compila o front (`npm ci` e `npm run build`); Python 3.12 slim instala a plataforma e a vertical de imóveis com `uv sync --locked`, sem dependências de desenvolvimento.
3. **Um processo.** O contêiner aplica as migrações (`migrar`) e sincroniza o catálogo (`sincronizar`) e então roda `servir` com o agendador ligado, um worker (D107, D111).
4. **Só esta máquina.** A porta publicada fica em `127.0.0.1` (D11), com o número configurável no `.env` (padrão 8000).
5. **Token obrigatório no Docker.** Dentro do contêiner a API escuta em `0.0.0.0`, e a D122 (item 2) recusa `IMOVEIS_AUTH=desligada` nesse caso; a regra fica. Isso resolve a pendência da D122 para a S11.
6. **Dados em volume nomeado** (não em pasta do Windows, por causa do SQLite em WAL; `05`, risco 9). `restart: unless-stopped`. Para o monitoramento rodar sempre, o Docker Desktop precisa iniciar com o Windows (D10); isso vai no README.
7. **Configuração por `.env`** (lido pelo `docker compose`, não pela plataforma, D110 item 5): token e chaves VAPID, gerados com `docker compose run --rm` e os comandos `gerar-token` e `gerar-vapid`.
8. **README reescrito:** o que é, instalação com Docker, primeiro monitoramento, atualização e cópia de segurança do volume. O `CONTRIBUTING.md` continua sendo o guia de desenvolvimento.
9. **CI** ganha um job que monta a imagem, sem publicá-la.

## Consequências

- O celular continua de fora (D11); a S11 não traz HTTPS. O acesso remoto (Tailscale, recomendado na D11) fica para uma fatia própria, com decisão nova.
- O build baixa as imagens base e as dependências (PyPI e npm) dentro da imagem.
- A pendência da D10 (conectividade no servidor final) fica para um teste autorizado de dentro do contêiner.
- Complementa D10, D11, D107, D111, D122 e a fatia 11 do `05`; substitui o esboço de dois serviços do `05` (seção 2.7).

> **Nota (2026-12-14, implementação):** a pasta do front vem de `IMOVEIS_WEB_DIR` (vazia: a API não serve arquivos; pasta sem `index.html` é recusada). Ficam abertos só `/` e os arquivos que existem na pasta; caminho desconhecido não cai no `index.html`. A imagem (`Dockerfile` na raiz) roda como usuário `app`, fixa `IMOVEIS_HOST=0.0.0.0`, `IMOVEIS_DB_PATH=/data/imoveis.db` e `IMOVEIS_WEB_DIR=/app/web`, tem `HEALTHCHECK` em `/health` e entra por `docker/entrypoint.sh` (`migrar`, `sincronizar`, `servir`; com argumentos, `scraper-platform <args>`). O compose (`name: scraper-searcher`) repassa do `.env` só `IMOVEIS_API_TOKEN` e as duas `IMOVEIS_VAPID_*`, e publica `127.0.0.1:${IMOVEIS_PORT:-8000}`.

> **Nota (2026-12-14, D126):** o token deixa de ser obrigatório no Docker (item 5); `IMOVEIS_AUTH` vem do `.env` e a porta é a mesma dentro e fora do contêiner (item 4).
