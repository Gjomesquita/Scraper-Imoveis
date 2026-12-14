import { createContext, useContext } from 'react';

import { criarCliente, type ClienteApi } from '../api/client';
import type { components } from '../api/types.gen';

// Sessão do app: o cliente da API já com URL e token (ou sem token, se a API estiver com a
// autenticação desligada, D122). Quem não tem sessão vê o TokenGate.

/** Modo de autenticação que o `/health` informa (D122 item 4). */
export type ModoAutenticacao = components['schemas']['Saude']['autenticacao'];

export interface Sessao {
  cliente: ClienteApi;
  /** `desligada`: o painel mostra "Trocar API" em vez de "Sair" (D122 item 8). */
  autenticacao: ModoAutenticacao;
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
 * Modo de autenticação da API em `baseUrl`, pelo `/health` (aberto, D112 item 3). `null` quando
 * o `/health` não responde ou responde sem o campo: quem chamou age como no modo `token`
 * (D122 item 9).
 */
export async function lerModo(
  baseUrl: string,
  f?: typeof fetch,
): Promise<ModoAutenticacao | null> {
  try {
    const cliente = criarCliente({ baseUrl, token: null, fetch: f });
    const saude = await cliente.pedir<{ autenticacao?: unknown } | null>('GET', '/health');
    const modo = saude?.autenticacao;
    return modo === 'token' || modo === 'desligada' ? modo : null;
  } catch {
    return null;
  }
}

/** A API pede token e o campo veio vazio. */
export class TokenFaltando extends Error {
  constructor() {
    super('Informe o token');
    this.name = 'TokenFaltando';
  }
}

/**
 * Confere URL e token antes de entrar e devolve o token a usar: `null` se a API estiver com a
 * autenticação desligada (D122 item 8). `GET /verticais` exige token no modo `token` (D112 item
 * 2), então 401 diz token errado e erro de rede diz URL errada ou API fora do ar.
 */
export async function verificarAcesso(
  baseUrl: string,
  token: string,
  f?: typeof fetch,
): Promise<string | null> {
  const modo = await lerModo(baseUrl, f);
  const usado = modo === 'desligada' ? null : token.trim();
  if (usado === '') throw new TokenFaltando();
  await criarCliente({ baseUrl, token: usado, fetch: f }).pedir('GET', '/verticais');
  return usado;
}
