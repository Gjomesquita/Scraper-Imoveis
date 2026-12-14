import { lerUrlSalva, type Armazenamento } from '../auth/storage';

// Ordem de resolução da URL da API (D115 item 3, `05` seção 3.4); cada nível sobrepõe o seguinte:
// 1. valor salvo pela pessoa (`localStorage`);
// 2. `/config.json` servido junto do front (editável sem rebuild);
// 3. `VITE_API_URL` (build);
// 4. mesma origem (string vazia).
// Nenhum endereço fixo no código: em desenvolvimento quem aponta para 127.0.0.1:8000 é o
// `config.dev.json`, servido como `/config.json` só pelo servidor do Vite.

export type OrigemUrl = 'salva' | 'config.json' | 'VITE_API_URL' | 'mesma origem';

export interface UrlResolvida {
  url: string;
  origem: OrigemUrl;
}

export interface DependenciasUrl {
  armazenamento?: Armazenamento;
  fetch?: typeof fetch;
  /** `import.meta.env.VITE_API_URL`. */
  envUrl?: string | undefined;
}

/** Sem barra no fim, para juntar com os caminhos (`/monitoramentos`). */
export const normalizarUrl = (url: string): string => url.trim().replace(/\/+$/, '');

/** `apiUrl` do `/config.json`; ausente, vazio ou ilegível conta como não definido. */
export async function lerConfigJson(f: typeof fetch = fetch): Promise<string | null> {
  try {
    // Sem cache: o arquivo é editável sem rebuild, e o service worker não o guarda (D115 item 2).
    const resposta = await f('/config.json', { cache: 'no-store' });
    if (!resposta.ok) return null;
    const corpo: unknown = await resposta.json();
    if (corpo && typeof corpo === 'object' && 'apiUrl' in corpo) {
      const { apiUrl } = corpo as { apiUrl: unknown };
      if (typeof apiUrl === 'string' && apiUrl.trim()) return normalizarUrl(apiUrl);
    }
    return null;
  } catch {
    return null;
  }
}

/** URL padrão, sem o valor salvo: `/config.json` → `VITE_API_URL` → mesma origem. */
export async function resolverUrlPadrao(deps: DependenciasUrl = {}): Promise<UrlResolvida> {
  const doConfig = await lerConfigJson(deps.fetch ?? fetch);
  if (doConfig) return { url: doConfig, origem: 'config.json' };
  const env = 'envUrl' in deps ? deps.envUrl : (import.meta.env.VITE_API_URL as string | undefined);
  if (env && env.trim()) return { url: normalizarUrl(env), origem: 'VITE_API_URL' };
  return { url: '', origem: 'mesma origem' };
}

export async function resolverUrlApi(deps: DependenciasUrl = {}): Promise<UrlResolvida> {
  const salva = lerUrlSalva(deps.armazenamento ?? localStorage);
  if (salva) return { url: normalizarUrl(salva), origem: 'salva' };
  return resolverUrlPadrao(deps);
}
