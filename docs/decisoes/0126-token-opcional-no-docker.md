# D126: Token opcional no Docker com porta só local

- Data: 2026-12-14
- Estado: Decidido

## Contexto

No Docker (D125), a API escuta em `0.0.0.0` dentro do contêiner, mas a porta é publicada só em `127.0.0.1`. A D122 (item 2) recusa `IMOVEIS_AUTH=desligada` com host fora desta máquina, e a D125 (item 5) manteve a regra; o autor precisa colar o token no navegador. A regra olha o endereço de dentro do contêiner, não o que de fato fica acessível. Além disso, com o front servido pela API na mesma origem (D125 item 1), o navegador manda `Origin` igual ao endereço do app nos pedidos que alteram dados, e o filtro da D122 (item 3) só aceita as origens de `IMOVEIS_CORS_ORIGINS`.

## Decisão

1. **`IMOVEIS_PUBLICACAO_LOCAL`** (booleana, padrão falsa), fixada como verdadeira só pela imagem Docker: diz que a porta foi publicada só em `127.0.0.1`. Com ela, `IMOVEIS_AUTH=desligada` vale mesmo com `IMOVEIS_HOST=0.0.0.0`. Fora disso, a regra da D122 item 2 continua.
2. **Compose:** `IMOVEIS_AUTH` vem do `.env` (padrão `token`). A publicação em `127.0.0.1` continua fixa no `docker-compose.yml`. A porta é a mesma dentro e fora do contêiner (`IMOVEIS_PORT`, padrão 8000), para o filtro de `Host` conferir a porta que o navegador usa.
3. **As proteções da D122 item 3 continuam:** `Host` desta máquina na porta configurada; com `Origin`, só origens aceitas; aviso no log ao subir sem token.
4. **A própria origem do app é aceita** no modo `desligada`: `http://localhost:{porta}`, `http://127.0.0.1:{porta}` e `http://[::1]:{porta}`, além das de `IMOVEIS_CORS_ORIGINS`.
5. Para usar sem token: `IMOVEIS_AUTH=desligada` no `.env` e `docker compose up -d`.

## Consequências

- Publicar a porta em `0.0.0.0` mantendo `IMOVEIS_PUBLICACAO_LOCAL` deixaria a API aberta na rede sem token; o compose e o README avisam.
- O acesso pelo celular (D11) exigirá o token de volta.
- Ajusta a D122 (itens 2 e 3) e a D125 (itens 4 e 5).
