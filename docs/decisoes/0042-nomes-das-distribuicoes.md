# D42: nomes das distribuições do workspace

- Data: 2026-12-07
- Estado: Decidido

## Contexto

A D31 fixou os nomes de import (`scraper_engine`, `scraper_platform`, `scraper_imoveis`) e as distribuições `scraper-engine`, `scraper-platform` e `scraper-imoveis`. O rascunho do S4 (`docs/plano/05-estudo-portar-e-monorepo.md`, seção 2.2), porém, usava `scraper-imoveis` para o projeto raiz do workspace e `scraper-imoveis-vertical` para a vertical. Os dois textos divergiam.

## Decisão

- A vertical de imóveis se distribui como **`scraper-imoveis`** (import `scraper_imoveis`), como na D31.
- O projeto raiz do workspace uv se chama **`scraper-searcher`**. Ele só compõe os membros e concentra as ferramentas; não é publicado.
- `scraper-engine` e `scraper-platform` ficam como na D31.

## Consequências

- O nome `scraper-imoveis-vertical` do rascunho do S4 não é usado.
- Se algum pacote for publicado no PyPI, conferir antes se os nomes estão livres.
