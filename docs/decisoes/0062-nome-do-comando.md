# D62: O comando é `scraper-engine scrape`

- Data: 2026-12-07
- Estado: Decidido

## Contexto

O PRD (M12) escreve só `scrape`; o `05` previa `scraper-platform serve` para a plataforma.

## Decisão

O script de console do engine é `scraper-engine`, com o subcomando `scrape` (também `python -m scraper_engine scrape`).

## Consequências

Deixa espaço para outros subcomandos do engine e segue o padrão da plataforma. O M12 do PRD fica com esta nota.
