# D54: Argumentos do CLI `scrape` na S4

- Data: 2026-12-07
- Estado: Decidido

## Contexto

O PRD (M12) e o `05` pedem `scrape --spec --params`. O engine ainda não monta URL a partir de parâmetros (isso é da S5); hoje os parâmetros só alimentam os pós-processadores da vertical (filtro de finalidade, cidade e bairro).

## Decisão

Na S4: `scrape --spec <yaml> --url <url> [--url ...] [--params <json|->] [--bruto]`. `--url` é obrigatório e repetível; `--params` vai só para os pós-processadores. Na S5, com o construtor de URL, `--url` passa a ser opcional e `--params` também gera as URLs.

## Consequências

O M12 do PRD ganha nota. O formato final de `--params` é o do Pydantic da vertical (C13), definido quando houver o construtor de URL.
