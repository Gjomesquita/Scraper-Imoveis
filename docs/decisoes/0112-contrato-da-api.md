# D112: Contrato da API HTTP (S8)

- Data: 2026-12-12
- Estado: Decidido

## Contexto

O `05` (fatia 8, issues 26 a 28) pede `create_app(settings)`, token, CORS, OpenAPI, `/health`, rotas de verticais e testes herméticos, mas deixa abertos o uso de Pydantic na plataforma (D104 e D108 diziam "sem Pydantic"), o formato do token, a proteção de `/docs`, o schema da vertical, a paginação e o nome do comando.

## Decisão

1. **Pydantic** é permitido nos modelos de entrada e saída da API e declarado no `pyproject` da plataforma. O store e a `Config` continuam em dataclass, sem `pydantic-settings` e sem ler `.env` (D104, D108, D110).
2. **Token** em `IMOVEIS_API_TOKEN`, obrigatório, com no mínimo 32 caracteres; sem ele `servir` recusa subir. Enviado como `Authorization: Bearer` (D29) e comparado com `secrets.compare_digest`. Sem token ou com token errado: 401 em tudo menos `/health`.
3. **`/docs` e `/openapi.json`** ficam atrás do token. **`/health`** é aberto e diz `ok` e se o agendador está ligado no processo.
4. **CORS** só para as origens de `IMOVEIS_CORS_ORIGINS`. Host e porta de `IMOVEIS_HOST` e `IMOVEIS_PORT` (D11).
5. **Verticais.** `GET /verticais` lista slug, nome e fontes (slug e se está ativa). `GET /verticais/{slug}/schema` devolve o `model_json_schema()` do `modelo_params` da vertical, e 404 se ela não tiver modelo. Dicas de interface (`x-ui`) ficam para a S9.
6. **Listas** com `limite` e `deslocamento` (teto de 200), em ordem de `ultima_vez`. Filtros por UF, distância e preço ficam no front (S9) até decisão nova.
7. **Verificações:** leitura paginada por monitoramento. Saúde da fonte e "tentar agora" (S2-10) ficam fora da S8.
8. **Parâmetros** validados com a validação da vertical ao criar e ao editar o monitoramento; violação de `CHECK` do banco vira 422, não 500.
9. **Exclusão:** `DELETE /monitoramentos/{id}` apaga; arquivar é pelo `PATCH` do estado.
10. **Eventos:** só "marcar todos como vistos" (função existente). Rotas de notificação ficam para a S10.
11. **Comando:** subcomandos `servir` (Uvicorn com um worker) e `gerar-token` (`secrets.token_urlsafe(32)`). `servir` recusa banco não migrado e não sincroniza o catálogo sozinho.
12. **Dependências:** `fastapi` e `uvicorn` na plataforma; `httpx` no grupo de desenvolvimento, para o cliente de teste.

## Consequências

- Substitui o nome `serve` da D108 item 8 por `servir`.
- Complementa D11, D29, D104, D108, D110 e D111.

> **Nota (2026-12-12):** a parte de `/docs` do item 3 foi substituída pela D113 item 1 (sem `/docs` e `/redoc`).

> **Nota (2026-12-13):** o item 2 foi substituído em parte pela D122: o token só é obrigatório no modo `IMOVEIS_AUTH=token`, que é o padrão; com `desligada`, a API local aceita pedidos sem token.
