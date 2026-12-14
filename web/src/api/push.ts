// Rotas de push da S10, conforme o "Contrato entre servidor e front" da D124. Tipos próprios e
// mínimos: o `types.gen.ts` ainda não tem estas rotas (o servidor regenera o `openapi.json` em
// paralelo); depois de regenerado, estes tipos podem passar a vir de `components['schemas']`.
import type { ClienteApi } from './client';

/** `GET /push/chave` → 200; 503 se o servidor não tiver chave VAPID (D124 item 7). */
export interface ChavePush {
  chave_publica: string;
}

/** Corpo de `POST /push/assinaturas`: `PushSubscription.toJSON()` mais o `user_agent`. */
export interface NovaAssinatura {
  endpoint: string;
  keys: { p256dh: string; auth: string };
  user_agent: string | null;
}

/** `POST /push/teste` → 200. */
export interface ResultadoTestePush {
  enviadas: number;
  falhas: number;
}

export const obterChavePush = (c: ClienteApi) => c.pedir<ChavePush>('GET', '/push/chave');

/** 201; o mesmo `endpoint` atualiza as chaves e reativa. */
export const registrarAssinatura = (c: ClienteApi, assinatura: NovaAssinatura) =>
  c.pedir<unknown>('POST', '/push/assinaturas', { corpo: assinatura });

/** 204, inclusive para endpoint desconhecido. */
export const removerAssinatura = (c: ClienteApi, endpoint: string) =>
  c.pedir<void>('DELETE', '/push/assinaturas', { corpo: { endpoint } });

/** Envia uma notificação de teste a todas as inscrições ativas; 503 sem chave. */
export const enviarTestePush = (c: ClienteApi) =>
  c.pedir<ResultadoTestePush>('POST', '/push/teste');
