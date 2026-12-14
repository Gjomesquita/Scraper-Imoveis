# D124: Notificações push (S10)

- Data: 2026-12-13
- Estado: Decidido

## Contexto

A fatia 10 do `05` (seção 8, issues 33 e 34) pede Web Push (VAPID): inscrições em tabela, chave VAPID pela API, textos por vertical, link para o monitoramento, `tag` por monitoramento, remoção de inscrição morta (404/410) e envio fora do laço bloqueante. O PRD pede notificação de novidade e de mudança de preço (I7, I12) com texto da vertical. A D35 confirmou push na abertura do disjuntor (S2-10). A D115 deixou `push` e `notificationclick` do service worker para a S10.

Já existem: as tabelas `evento` (com `notificado_em`) e `push_assinatura` (migração `0001_inicial.sql`; dicionário 4.8 e 4.9), `monitoramento.notificar`, e na plataforma `listar_eventos_para_notificar` e `marcar_notificados`. O `05` previa `push_subscription` com coluna `kind`; a migração (que prevalece) tem `push_assinatura` sem ela.

## Decisão

1. **Canal.** Web Push com `pywebpush` e `py-vapid` (MPL-2.0, D25). Na plataforma, uma interface de canal (`NotificationChannel`) e a implementação Web Push; o envio roda fora do laço de eventos. A tabela fica como na migração, sem `kind`; outro canal é decisão nova.
2. **Uma notificação por monitoramento a cada execução**, depois de gravada a verificação (agendada ou "executar agora"; a busca avulsa não notifica). Junta as novidades (`novo`) e as quedas de preço (`queda_preco`) pendentes do monitoramento numa só mensagem. `tag` = `mon-{id}`: a nova substitui a anterior do mesmo monitoramento.
3. **`reaparecido` não notifica.** Continua na lista de novidades.
4. **Fonte bloqueada.** Na transição do disjuntor de uma fonte para aberto, uma notificação na hora, uma vez, sem passar pela fila de eventos. `tag` = `fonte-{slug}`.
5. **Sem fila acumulada.** Os eventos da execução são marcados como notificados (`notificado_em`) mesmo sem inscrição ativa ou sem chave VAPID configurada; nada é reenviado depois.
6. **Textos da vertical** num arquivo `notificacao.yaml` na pasta do `vertical.yaml` da vertical, lido pela plataforma. O motor não sabe de notificações. O texto da fonte bloqueada é da plataforma.
7. **Chaves VAPID.** `scraper-platform gerar-vapid` gera o par. A chave privada e o assunto vêm de `IMOVEIS_VAPID_PRIVATE_KEY` e `IMOVEIS_VAPID_SUBJECT` (já em `.env.example`); a pública é derivada da privada e servida pela API. Sem chave privada, o push fica desligado (aviso no log) e o resto funciona.
8. **Falhas de envio.** 404 ou 410 do serviço de push desativa a inscrição (`ativa = 0`); outra falha soma `falhas_consecutivas`; sucesso zera e grava `ultimo_envio_ok_em`. Falha de envio nunca derruba a execução.

### Contrato entre servidor e front

Todas as rotas exigem autenticação como as demais (D112, D122).

- `GET /push/chave` → `200 {"chave_publica": "<base64url>"}`; `503` se não houver chave configurada.
- `POST /push/assinaturas` com `{"endpoint": str, "keys": {"p256dh": str, "auth": str}, "user_agent": str | null}` (o formato de `PushSubscription.toJSON()` mais o `user_agent`) → `201`. Mesmo `endpoint` atualiza as chaves e reativa.
- `DELETE /push/assinaturas` com `{"endpoint": str}` → `204` (desativa; endpoint desconhecido também `204`).
- `POST /push/teste` → `200 {"enviadas": int, "falhas": int}`: envia uma notificação de teste a todas as inscrições ativas; `503` sem chave.
- Conteúdo da notificação (JSON cifrado no push): `{"title": str, "body": str, "tag": str, "data": {"url": str, "type": "novidades" | "fonte_bloqueada" | "teste"}}`.
- `data.url` de novidades é `/?monitoramento={id}`: o front abre a lista de ofertas desse monitoramento. Nos demais tipos, `/`.

## Consequências

- O celular só recebe push com o app em HTTPS (contexto seguro); fica para a S11 (D11). No computador, `localhost` serve para testar.
- Enviar uma notificação real passa pelo serviço de push do navegador (externo); os testes usam canal falso e o teste real depende de autorização do autor.
- Complementa D35 (S2-10), D115 (item 2) e a fatia 10 do `05`; o `05` (`push_subscription.kind`) fica superado pela migração.

> **Nota (2026-12-14, teste real autorizado):** no Chrome do autor (app compilado em `localhost`, chaves VAPID de teste), a inscrição pelo serviço de push do Google e o envio pela rota `POST /push/teste` funcionaram; a notificação apareceu e o clique abriu o app.
