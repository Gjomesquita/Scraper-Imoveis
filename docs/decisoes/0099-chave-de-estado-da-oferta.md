# D99: Chave de estado da `oferta` e o que se atualiza no lugar

- Data: 2026-12-11
- Estado: Decidido

## Contexto

A migração e o dicionário (4.5) dizem "todos os campos acima, menos as flags", o que incluiria `anunciado_em`, `localizacao_texto` e `atributos_json` (com `renovado_ha_s`), que mudam a cada renovação e criariam uma oferta nova a cada bump. O `repo.py` de referência usa 13 campos.

## Decisão

A `chave_estado` é a lista JSON compacta, em ordem fixa, de: `finalidade`, `preco_venda_cent`, `preco_aluguel_cent`, `condominio_cent`, `iptu_cent`, `tipo_imovel_id`, `area_m2`, `quartos`, `banheiros`, `vagas`, `uf`, `cidade`, `bairro`. Quando a chave é igual, atualizam no lugar da oferta corrente: `visto_ate`, as três flags de destaque, `profissional`, `preco_anterior_fonte_cent`, `anunciado_em`, `localizacao_texto` e `atributos_json`.

## Consequências

Substitui a descrição textual da chave na migração e no dicionário. Mudar a lista depois reabre todas as ofertas, então ela só muda por nova decisão.
