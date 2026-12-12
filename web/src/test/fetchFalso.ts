import { vi } from 'vitest';

export interface Chamada {
  url: string;
  metodo: string;
  cabecalhos: Record<string, string>;
  corpo: unknown;
}

export type Responder = (chamada: Chamada) => Response | Promise<Response>;

export const json = (corpo: unknown, status = 200): Response =>
  new Response(JSON.stringify(corpo), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });

/** `fetch` simulado, sem rede: registra as chamadas e responde pela função dada. */
export function fetchFalso(responder: Responder) {
  const chamadas: Chamada[] = [];
  const f = vi.fn(async (entrada: RequestInfo | URL, init?: RequestInit) => {
    const chamada: Chamada = {
      url: String(entrada),
      metodo: init?.method ?? 'GET',
      cabecalhos: { ...(init?.headers as Record<string, string> | undefined) },
      corpo: typeof init?.body === 'string' ? (JSON.parse(init.body) as unknown) : undefined,
    };
    chamadas.push(chamada);
    return responder(chamada);
  });
  return { fetch: f as unknown as typeof fetch, chamadas };
}
