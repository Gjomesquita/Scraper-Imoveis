# Como contribuir

## Ambiente

Requisitos: [uv](https://docs.astral.sh/uv/) (ele baixa o Python indicado em `.python-version`).

```sh
uv sync            # cria .venv com os três pacotes do workspace e o grupo dev
cp .env.example .env   # só quando for rodar a plataforma
```

O monorepo é um workspace uv com três pacotes (layout `src/`):

| Diretório            | Distribuição       | Import             |
| -------------------- | ------------------ | ------------------ |
| `engine/`            | `scraper-engine`   | `scraper_engine`   |
| `platform/`          | `scraper-platform` | `scraper_platform` |
| `verticals/imoveis/` | `scraper-imoveis`  | `scraper_imoveis`  |

## Testes, lint e tipos

```sh
uv run pytest                     # todos os testes, exceto os marcados `live`
uv run ruff check .               # lint
uv run ruff format --check .      # formatação (use `uv run ruff format .` para corrigir)
uv run mypy --strict engine/src   # o motor é tipado em modo estrito
uv run mypy platform/src verticals/imoveis/src tests scripts
uv run python scripts/check_architecture.py
```

Job "engine isolado" (garante que o motor não depende de nada de fora dele):

```sh
uv sync --locked --only-group dev                     # só as ferramentas (pytest etc.)
uv sync --locked --package scraper-engine --inexact   # + só o motor, sem remover as ferramentas
uv run --no-sync pytest engine/tests
# nesse ambiente `import scraper_platform` e `import scraper_imoveis` falham
uv sync --locked                  # volta ao ambiente completo
```

## Rodar a plataforma

As variáveis `IMOVEIS_*` vêm do ambiente do processo; o arquivo `.env` não é lido (D110). Veja `.env.example`.

```sh
uv run scraper-platform gerar-token      # imprime um token; ponha em IMOVEIS_API_TOKEN
uv run scraper-platform gerar-vapid      # imprime a linha IMOVEIS_VAPID_PRIVATE_KEY=... (push, D124)
uv run scraper-platform migrar           # cria ou atualiza o banco (IMOVEIS_DB_PATH ou --db)
uv run scraper-platform sincronizar      # carrega as verticais instaladas no catálogo
uv run scraper-platform servir           # API em IMOVEIS_HOST:IMOVEIS_PORT, com o agendador se IMOVEIS_SCHEDULER_ENABLED=true
uv run scraper-platform agendador        # só o agendador, sem API
```

Notificações push (D124): com `IMOVEIS_VAPID_PRIVATE_KEY` e `IMOVEIS_VAPID_SUBJECT`
(`mailto:` ou `https://`), cada execução de monitoramento com `notificar` ligado manda uma
notificação com as novidades e quedas de preço, e a abertura do disjuntor de uma fonte manda um
aviso. Sem a chave, o push fica desligado e o resto funciona; chave inválida ou sem assunto faz
`servir` e `agendador` recusarem a subida. O celular só recebe push com o app em HTTPS; no
computador, `localhost` serve.

Um só processo com o agendador ligado por banco (D107, D111): ou `servir` com `IMOVEIS_SCHEDULER_ENABLED=true`, ou `agendador`, nunca os dois.

Front pela API (D125 item 1): com `IMOVEIS_WEB_DIR` apontando para a saída do `npm run build`
(`web/dist`), o `servir` serve também o front na mesma origem, com os arquivos abertos e as
rotas da API com token; sem a variável, nenhum arquivo é servido.

## Imagem Docker

O `Dockerfile` e o `docker-compose.yml` da raiz montam o produto numa imagem só (D125); o uso
está no `README.md`. Para conferir o build: `docker compose build`.

## Regra de dependência entre pacotes

```
engine    <-  platform, verticals/*   (ambos dependem do motor)
engine    -/-> platform, verticals    (o motor não conhece ninguém)
verticals -/-> platform
platform  -/-> verticals              (a plataforma descobre verticais por entry points)
```

O uv não impede um membro de importar outro, então a regra é conferida por
`scripts/check_architecture.py` (análise com `ast`), que também roda como teste em
`tests/test_architecture.py`. Uma violação faz o script sair com código 1, listando
`arquivo:linha`.

## Convenções

- **Sem `print`** (regra `T20` do ruff): use `logging` ou escreva em `sys.stdout`/`sys.stderr`
  explicitamente quando a saída fizer parte da interface de linha de comando.
- Nomes de arquivos de teste únicos no repositório (ex.: `test_engine_*.py`), mesmo com
  `--import-mode=importlib`.
- **Testes `live`** (marcador `@pytest.mark.live`) fazem requisições reais a sites. Eles
  **nunca** rodam no CI e só podem ser executados localmente, manualmente e com autorização
  explícita: `uv run pytest -m live`.
- HTML bruto capturado não entra no repositório; só fixtures reduzidas e anonimizadas
  (ver `.gitignore`).
