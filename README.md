# Scraper-Imoveis

Busca e monitoramento de imóveis (aluguel e compra) no Brasil, com a OLX Imóveis como primeira fonte. Você descreve o que procura (cidade, tipo, faixa de preço), e o programa confere os anúncios no horário que você escolher, guarda o histórico de preço, marca as novidades e avisa por notificação no navegador. Por baixo há um motor de scraping declarativo, independente de assunto. Uso pessoal e open source.

O programa roda no seu computador (ou num mini-servidor de casa) e só atende esta máquina: a página e a API ficam em `http://127.0.0.1:8000`.

## Instalação com Docker

Requisitos: [Docker Desktop](https://www.docker.com/products/docker-desktop/) (no Windows, com o WSL 2) e o Git. Os comandos abaixo são para o PowerShell; no Linux e no macOS, troque `copy` por `cp`.

1. **Baixe o código:**

   ```powershell
   git clone https://github.com/Gjomesquita/Scraper-Imoveis.git
   cd Scraper-Imoveis
   copy .env.example .env
   ```

2. **Gere o token de acesso** e cole o resultado em `IMOVEIS_API_TOKEN=` no `.env`. O token é a senha da página e da API; guarde-o.

   Se só você usa este computador, dá para dispensar o token: ponha `IMOVEIS_AUTH=desligada` no `.env`. A página e a API passam a atender sem senha, mas só pedidos desta máquina (D126). Não troque o `127.0.0.1` da porta no `docker-compose.yml`: com o token desligado, a API ficaria aberta na rede.

   ```powershell
   docker compose run --rm app gerar-token
   ```

   Na primeira vez esse comando monta a imagem (baixa o Python, o Node e as dependências), o que leva alguns minutos.

3. **(Opcional) Notificações no navegador:** gere as chaves e cole a linha `IMOVEIS_VAPID_PRIVATE_KEY=...` no `.env`, no lugar da que está vazia. Troque também o `IMOVEIS_VAPID_SUBJECT` por um `mailto:` seu. Sem a chave, tudo funciona, só sem notificação.

   ```powershell
   docker compose run --rm app gerar-vapid
   ```

4. **Suba:**

   ```powershell
   docker compose up -d
   ```

   O contêiner cria o banco, carrega o catálogo de fontes e sobe a API e o agendador. Confira com `docker compose ps` (o estado fica `healthy` depois de alguns segundos) e veja o registro com `docker compose logs -f`.

Para usar outra porta, mude `IMOVEIS_PORT` no `.env` e rode `docker compose up -d` de novo. Do `.env`, o Docker usa só `IMOVEIS_PORT`, `IMOVEIS_API_TOKEN` e as duas `IMOVEIS_VAPID_*`.

### Deixar rodando sempre

Os monitoramentos só rodam com o contêiner no ar. Ele volta sozinho depois de uma queda ou de reiniciar o Docker (`restart: unless-stopped`), mas o Docker Desktop precisa abrir com o Windows: em **Settings > General**, ligue **Start Docker Desktop when you sign in to your computer**. O computador também precisa estar ligado e com internet nos horários dos monitoramentos.

## Primeiro monitoramento

1. Abra `http://127.0.0.1:8000` no navegador.
2. Na tela de entrada, deixe **URL da API** vazio (a API está na mesma origem da página), cole o **Token** do `.env` e clique em **Entrar**.
3. Clique em **Novo monitoramento**, dê um **Título**, escolha o **Assunto** (imóveis), a **Frequência** e a hora, preencha os parâmetros da busca (UF, cidade, tipo, faixa de preço...) e clique em **Criar monitoramento**. Ele roda no próximo horário; os resultados aparecem em **Ver ofertas**.
4. Para receber avisos de novidades e quedas de preço, clique em **Ativar notificações**, aceite o pedido do navegador e use **Enviar teste** para conferir. Isso só aparece se você fez o passo 3 da instalação.

O celular ainda não acessa o programa: o acesso de fora desta máquina fica para depois, com HTTPS (decisões D11 e D125).

## Parar, atualizar e ver o registro

```powershell
docker compose stop            # para (os dados ficam)
docker compose start           # volta
docker compose logs -f         # registro ao vivo (Ctrl+C sai)
```

Para atualizar para uma versão nova do código:

```powershell
git pull
docker compose up -d --build
```

O contêiner aplica as migrações do banco na subida. Os dados ficam no volume `scraper-searcher_dados` e sobrevivem a `stop`, `restart`, `down` e `up --build`. **Não use `docker compose down -v`**: o `-v` apaga o volume, com todos os monitoramentos e o histórico.

## Cópia de segurança

O banco é um arquivo SQLite (`/data/imoveis.db`) dentro do volume. Para copiar, pare o contêiner (assim o SQLite fecha o arquivo por inteiro), copie e suba de novo:

```powershell
docker compose stop
docker compose cp app:/data/imoveis.db .\imoveis-copia.db
docker compose start
```

Para restaurar uma cópia (substitui o banco atual), com a cópia na pasta do projeto:

```powershell
docker compose stop
docker compose run --rm --no-deps -v "${PWD}:/copia" --entrypoint cp app /copia/imoveis-copia.db /data/imoveis.db
docker compose start
```

## Desenvolvimento

O guia de desenvolvimento (ambiente com `uv`, testes, lint, rodar a plataforma e o front sem Docker) está no [`CONTRIBUTING.md`](CONTRIBUTING.md). O monorepo tem quatro partes:

- **Motor** (`engine/`): uma fonte é descrita por uma spec em YAML (como buscar, extrair e normalizar); incluir um site ou um assunto novo é escrever dados, não código. Funciona sozinho, por linha de comando, com saída JSONL.
- **Plataforma** (`platform/`): SQLite, monitoramentos, histórico de preço, novidades, agendamento, API e notificação push.
- **Vertical de imóveis** (`verticals/imoveis/`): parâmetros, atributos e regras de imóveis; primeira fonte, OLX Imóveis.
- **Web** (`web/`): interface PWA para criar monitoramentos e ver resultados.

Stack: Python (FastAPI), React com Vite e Mantine, SQLite, YAML validado por Pydantic v2, `curl_cffi` para as requisições, monorepo com `uv`, `pytest`, `ruff`, `mypy` e GitHub Actions; `npm` no front.

## Documentação

| Onde | O quê |
| --- | --- |
| [`docs/decisoes/`](docs/decisoes/README.md) | decisões a partir da D42 e como são registradas |
| [`docs/plano/00-decisoes.md`](docs/plano/00-decisoes.md) | registro histórico das decisões D1 a D41, evidência das PoCs e questões em aberto |
| [`docs/plano/prd.md`](docs/plano/prd.md) | requisitos do motor e do produto de imóveis |
| [`docs/plano/`](docs/plano) | estudos (S1 a S4), DDL tipado, dicionário de dados e regra de anonimização das fixtures |

## Aviso sobre conteúdo de terceiros

O produto lê anúncios públicos de portais. As fixtures de teste são reduzidas e anonimizadas (D41), e os Termos de Uso da OLX **não foram verificados**. A política de `robots.txt` é configurável por fonte e, para a OLX, foi uma decisão consciente do autor (D17).

## Licença

[Apache-2.0](LICENSE).
