# D55: O CLI do engine descobre a vertical por *entry point*

- Data: 2026-12-07
- Estado: Decidido

## Contexto

O CLI vive no engine, que não pode importar verticais (D2, `check_architecture`). O `05` (seção 2.2) só esboçou um entry point `scraper_engine.postprocessors`, sem decisão nem implementação.

## Decisão

Grupo de entry points **`scraper_engine.verticais`**: cada vertical registra, pelo nome do `vertical:` da spec, um objeto que dá o caminho do `vertical.yaml` e a tupla de pós-processadores. O CLI escolhe pelo `vertical:` da spec; vertical não instalada é erro de uso (código 2). `--bruto` pula a vertical e emite só a extração.

## Consequências

A vertical de imóveis registra o entry point no `pyproject.toml`. A plataforma (S6) usa o mesmo mecanismo para descobrir verticais.
