# Scraper-Imoveis

Motor de scraping declarativo, independente de assunto, e um primeiro produto construído sobre ele: **busca e monitoramento de imóveis** (aluguel e compra) no Brasil. Uso pessoal e open source.

> **Estado: planejamento concluído, implementação começando.** Ainda não há código executável. Esta ramificação traz a fatia S0 (decisões, licença e documentação). O plano de implementação está em [`docs/plano/05-estudo-portar-e-monorepo.md`](docs/plano/05-estudo-portar-e-monorepo.md), seção 5.

## Ideia

- **Motor** (`engine/`): uma fonte é descrita por uma spec em YAML (como buscar, extrair e normalizar); incluir um site ou um assunto novo é escrever dados, não código. Funciona sozinho, por linha de comando, com saída JSONL.
- **Plataforma** (`platform/`): SQLite, monitoramentos, histórico de preço, novidades, agendamento, API e notificação push.
- **Vertical de imóveis** (`verticals/imoveis/`): parâmetros, atributos e regras de imóveis; primeira fonte, OLX Imóveis.
- **Web** (`web/`): interface PWA para criar monitoramentos e ver resultados.

## Stack decidida

Python (FastAPI), React com Vite e Mantine, SQLite, YAML validado por Pydantic v2, `curl_cffi` para as requisições, monorepo com `uv`, `pytest`, `ruff`, `mypy` e GitHub Actions; `npm` no front.

## Documentação

| Onde | O quê |
| --- | --- |
| [`docs/decisoes/`](docs/decisoes/README.md) | como as decisões são registradas |
| [`docs/plano/00-decisoes.md`](docs/plano/00-decisoes.md) | registro de todas as decisões (D1 a D41), evidência das PoCs e questões em aberto |
| [`docs/plano/prd.md`](docs/plano/prd.md) | requisitos do motor e do produto de imóveis |
| [`docs/plano/`](docs/plano) | estudos (S1 a S4), DDL tipado, dicionário de dados e regra de anonimização das fixtures |

## Aviso sobre conteúdo de terceiros

O produto lê anúncios públicos de portais. As fixtures de teste são reduzidas e anonimizadas (D41), e os Termos de Uso da OLX **não foram verificados**. A política de `robots.txt` é configurável por fonte e, para a OLX, foi uma decisão consciente do autor (D17).

## Licença

[Apache-2.0](LICENSE).
