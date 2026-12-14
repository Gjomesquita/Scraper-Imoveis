# D44: build backend `hatchling` e versões do Python

- Data: 2026-12-07
- Estado: Decidido

## Contexto

O S4 deixou o build backend dos pacotes Python sem escolha (`hatchling` ou `uv_build`) e recomendou (R5) Python `>=3.11` com matriz de CI 3.11 a 3.14, já que o 3.10 saiu de suporte em 2026-10-01. As duas escolhas entraram no plano da fatia S1, aprovado pelo autor.

## Decisão

- Os pacotes `scraper-engine`, `scraper-platform` e `scraper-imoveis` usam **`hatchling`**, com layout `src/`.
- **`requires-python = ">=3.11"`**; desenvolvimento local em 3.12 (`.python-version`); CI em 3.11, 3.12, 3.13 e 3.14.

## Consequências

- O 3.15 entra na matriz quando as dependências binárias (`curl_cffi`) publicarem rodas.
- Trocar o backend depois é barato: só os `pyproject.toml` mudam.
