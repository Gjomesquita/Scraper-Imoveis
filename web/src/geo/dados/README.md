# `municipios.json`

Tabela dos municípios do Brasil no formato `[nome, UF, latitude, longitude]` (5.571 linhas, 27 UFs).
Usada no front para a escolha de cidades do formulário (widget `municipio`, D116 item 2, D119
item 3). A cor de distância (D115 item 6) saiu na D119; as coordenadas ficam na tabela, sem uso.

- **Origem:** IBGE, **não verificada** (D30, D115 item 7). O arquivo foi portado como está do
  Busca-rodas (`web-interface/src/data/municipios.json`, commit `080bdb1`); lá o comentário de
  `useMunicipios` diz "IBGE", mas o script que o gerou não foi encontrado.
- **SHA-256:** `ddd277a0768b7dfdf8b2014f580be6cdf0faf38c9088129222008352160b86df` (igual ao do
  `080bdb1`).
- **Pendência:** conferir a origem e a licença das coordenadas antes de publicar o repositório
  (D115 item 7).
