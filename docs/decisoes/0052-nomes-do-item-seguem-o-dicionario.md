# D52: os nomes do item da vertical seguem o dicionário de dados

- Data: 2026-12-07
- Estado: Decidido

## Contexto

Na primeira versão da S3, o item final da vertical de imóveis usava nomes próprios (`id`, `preco_venda`, `destaque`, `fixo_no_topo`...), diferentes das colunas de `anuncio` e `oferta` (`docs/plano/07-dicionario-de-dados.md`, seções 4.4 e 4.5). A plataforma (S6) precisaria de uma tabela de tradução.

## Decisão

Complementa a D51. Todo campo do item que tem coluna em `anuncio` ou `oferta` usa o **nome da coluna**: `codigo_na_fonte`, `localizacao_texto`, `preco_venda_cent`, `preco_aluguel_cent`, `total_mensal_cent`, `preco_anterior_fonte_cent`, `destaque_fonte`, `destaque_imobiliario`, `fixado_topo`, `atributos.condominio_cent`, `atributos.iptu_cent`. Campo sem coluna vai para `atributos` (D39): `renovado_ha_s` e `categoria_id`, movidos pelo pós-processador `mover_sem_coluna`.

## Consequências

- Exceções conscientes: `tipo_imovel` leva o slug (a coluna `tipo_imovel_id` é chave estrangeira; a S6 resolve slug para id); `fonte` e `coletado_em` são implícitos do engine; flags saem como `true`/`false` (a coluna é 0/1).
- Em aberto para o autor: `atributos` ainda mistura campos com coluna própria (condomínio, IPTU, área, quartos, banheiros, vagas, tipo) e campos de `atributos_json`, como a D51 manda; a S6 separa. Rever a D51 se preferir achatar o item.
- `vertical.yaml` segue em `versao: 1`, pois nada foi publicado ainda.
