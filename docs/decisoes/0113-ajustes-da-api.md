# D113: Ajustes e lacunas da API (S8)

- Data: 2026-12-12
- Estado: Decidido

## Contexto

A implementação de D111 e D112 encontrou casos que os docs não cobriam.

## Decisão

1. **Sem `/docs` e `/redoc`.** O Swagger busca `/openapi.json` sem o token e não abre no navegador. `/openapi.json` continua atrás do token (serve para o front gerar os tipos). Substitui a parte de `/docs` da D112 item 3.
2. **`PATCH /monitoramentos/{id}` é atômico:** a troca de fontes e os demais campos vão numa transação só.
3. **`referencia_cidade` e `referencia_uf`** são editáveis pelo `PATCH`.
4. **Rotas que a S9 vai usar**, finas sobre funções existentes do store:
   - favorito e exclusão de oferta por monitoramento (I9; dicionário 4.7);
   - sumidos (D98);
   - lista de eventos (novidades);
   - histórico de preço da oferta.
5. **Aceito como implementado:**
   - limite padrão de 50 itens nas listas, sem total na resposta;
   - 409 para execução manual ou busca avulsa sem fonte ativa e para catálogo desatualizado; 422 para vertical ou fonte inválida no corpo;
   - na busca avulsa, as fontes rodam em sequência, a resposta não traz estatísticas, e uma fonte com falha aparece com o próprio `outcome`;
   - `IMOVEIS_CORS_ORIGINS` vazia libera nenhuma origem;
   - ao encerrar o `servir`, a execução manual em andamento é cancelada e fechada como `falha` na hora (mesmo efeito da D110).
6. **Aviso do Starlette** sobre `httpx` no `TestClient` fica registrado; a troca de dependência só com verificação e decisão própria.

## Consequências

- Complementa D98, D110, D111 e D112.

> **Nota (2026-12-12): contrato das rotas do item 4 e escolhas aprovadas.** Todas exigem token e respondem 404 se o monitoramento não existe ou se o anúncio nunca apareceu nele.
>
> - `PUT /monitoramentos/{id}/ofertas/{anuncio_id}/favorito`, corpo `{favorito: bool}`: 204, 404, 422.
> - `PUT /monitoramentos/{id}/ofertas/{anuncio_id}/exclusao`, corpo `{excluido: bool, motivo?: "encerrado" | "descartado"}`: 204, 404, 422 (excluir sem motivo ou motivo inválido).
> - `GET /monitoramentos/{id}/ofertas/{anuncio_id}/historico` (`limite`, `deslocamento`): do mais antigo ao corrente.
> - `GET /monitoramentos/{id}/sumidos` (`n` opcional, padrão `opcoes.sumico_apos`; `limite`, `deslocamento`).
> - `GET /monitoramentos/{id}/eventos` (`so_nao_vistos`, `limite`, `deslocamento`): do mais novo ao mais antigo; `tipo` é `novo`, `queda_preco` ou `reaparecido`.
>
> Escolhas: marcas como dois `PUT` sem corpo na resposta (o front relê a lista); paginação de sumidos, eventos e histórico feita na rota (as funções do store não paginam; basta para o volume pessoal); histórico restrito a anúncios do monitoramento; `definir_fontes` mantido no store sem uso pela API.
