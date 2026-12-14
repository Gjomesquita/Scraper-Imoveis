# D77: Parâmetros de busca de imóveis: um objeto validado pela vertical

- Data: 2026-12-07
- Estado: Decidido

## Contexto

O PRD (I1, I2) lista os parâmetros; o `05` (3.5) esboçou `search_params` como lista de blocos e com `compra`; o C13 e a migração (`monitoramento.parametros_json`, `json_type = 'object'`) dizem um objeto. A URL da OLX exige a UF, que nenhum doc de parâmetros tinha. A vertical só lia `finalidade`, `cidade` e `bairros`.

## Decisão

Os parâmetros são **um objeto JSON** (vale a migração), validado por um modelo Pydantic da vertical de imóveis, com: `finalidade` (obrigatória; `venda` ou `aluguel`, os mesmos valores do item, D32), `uf` (obrigatória, duas letras, D23), `tipos` (lista de `tipo_imovel`), `cidade`, `bairros`, `preco_min_cent`, `preco_max_cent`, `quartos_min`, `area_min_m2`, `vagas_min`. Valores monetários em centavos (D36).

## Consequências

Na interface o rótulo de `venda` pode ser "Compra". O mesmo objeto vai para `monitoramento.parametros_json` na S6.

> **Nota (2026-12-12, D120):** `uf` saiu dos parâmetros; `cidades` é lista obrigatória de `{uf, nome}`.
