import { createContext, useContext } from 'react';

import { criarCliente, type ClienteApi } from '../api/client';

// Sessão do app: o cliente da API já com URL e token. Quem não tem sessão vê o TokenGate.

export interface Sessao {
  cliente: ClienteApi;
  /** Volta ao TokenGate (troca de URL ou de token). */
  sair: () => void;
}

export const SessaoContexto = createContext<Sessao | null>(null);

export function useSessao(): Sessao {
  const sessao = useContext(SessaoContexto);
  if (!sessao) throw new Error('useSessao fora do SessaoContexto');
  return sessao;
}

/**
 * Confere URL e token antes de entrar: `GET /verticais` exige token (D112 item 2), então 401
 * diz token errado e erro de rede diz URL errada ou API fora do ar.
 */
export async function verificarAcesso(
  baseUrl: string,
  token: string,
  f?: typeof fetch,
): Promise<void> {
  await criarCliente({ baseUrl, token, fetch: f }).pedir('GET', '/verticais');
}
