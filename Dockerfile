# syntax=docker/dockerfile:1
# Imagem única do produto (D125): a API serve também o front compilado, na mesma origem.
# Uso pelo docker-compose.yml da raiz; instalação no README.md.

# ---------------------------------------------------------------- front (D125 item 2)
FROM node:22-slim AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web/ ./
RUN npm run build

# ---------------------------------------------------------------- Python (D125 item 2)
FROM python:3.12-slim AS python
# Mesma versão do uv do desenvolvimento; vem do PyPI.
ARG UV_VERSION=0.12.0
RUN pip install --no-cache-dir "uv==${UV_VERSION}"
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PYTHON=/usr/local/bin/python3.12 \
    UV_PROJECT_ENVIRONMENT=/app/.venv
WORKDIR /src
# Primeiro só as dependências (camada que muda pouco), depois os pacotes do workspace.
COPY pyproject.toml uv.lock .python-version ./
COPY engine/pyproject.toml engine/
COPY platform/pyproject.toml platform/
COPY verticals/imoveis/pyproject.toml verticals/imoveis/
RUN uv sync --locked --no-dev --no-install-workspace
COPY engine/src engine/src
COPY platform/src platform/src
COPY verticals/imoveis/src verticals/imoveis/src
# Sem dependências de desenvolvimento; pacotes instalados (não editáveis) no .venv.
RUN uv sync --locked --no-dev --no-editable

# ---------------------------------------------------------------- imagem final
FROM python:3.12-slim
RUN groupadd --system app \
    && useradd --system --gid app --home-dir /app --no-create-home app \
    && mkdir -p /data \
    && chown app:app /data
COPY --from=python /app/.venv /app/.venv
COPY --from=web /web/dist /app/web
COPY LICENSE NOTICE /app/
COPY --chmod=755 docker/entrypoint.sh /usr/local/bin/entrypoint.sh
# Dentro do contêiner a API escuta em 0.0.0.0 (a porta publicada fica em 127.0.0.1, D125
# itens 4 e 5); banco no volume /data (item 6); agendador no mesmo processo (item 3).
ENV PATH=/app/.venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    IMOVEIS_HOST=0.0.0.0 \
    IMOVEIS_PORT=8000 \
    IMOVEIS_DB_PATH=/data/imoveis.db \
    IMOVEIS_WEB_DIR=/app/web \
    IMOVEIS_SCHEDULER_ENABLED=true \
    IMOVEIS_PUBLICACAO_LOCAL=true
USER app
WORKDIR /app
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
    CMD ["python", "-c", "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:%s/health' % os.environ.get('IMOVEIS_PORT', '8000'), timeout=4)"]
ENTRYPOINT ["entrypoint.sh"]
