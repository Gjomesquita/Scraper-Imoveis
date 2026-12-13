// Cliente HTTP único da API (D115 itens 3 e 4; `05` seção 3.4, issue 29): URL base resolvida
// fora daqui (`url.ts`), token em `Authorization: Bearer` (D29), sem o cabeçalho quando a API
// está com a autenticação desligada (D122 item 4), 401 avisa quem chamou para voltar ao
// `TokenGate`, e os dois formatos de `detail` do FastAPI viram mensagem legível.

export interface ItemDeValidacao {
  loc?: (string | number)[];
  msg?: string;
  type?: string;
}

/** Erro de resposta da API (ou de rede, com `status` 0). */
export class ErroApi extends Error {
  readonly status: number;
  readonly detalhe: unknown;

  constructor(status: number, mensagem: string, detalhe?: unknown) {
    super(mensagem);
    this.name = 'ErroApi';
    this.status = status;
    this.detalhe = detalhe;
  }
}

/** Local do erro de validação sem o prefixo `body`/`query`/`path` que o FastAPI põe. */
function local(loc: (string | number)[] | undefined): string {
  const partes = (loc ?? []).filter(
    (p, i) => !(i === 0 && (p === 'body' || p === 'query' || p === 'path')),
  );
  return partes.join('.');
}

/**
 * Mensagem do `detail` do FastAPI: texto (`HTTPException`, erro de parâmetros da vertical) ou
 * lista do 422 de validação (`[{loc, msg, type}]`). Outro formato: `null`.
 */
export function mensagemDoDetalhe(detail: unknown): string | null {
  if (typeof detail === 'string') return detail.trim() || null;
  if (Array.isArray(detail)) {
    const linhas = detail
      .map((item: ItemDeValidacao) => {
        if (!item || typeof item !== 'object' || !item.msg) return null;
        const onde = local(item.loc);
        return onde ? `${onde}: ${item.msg}` : item.msg;
      })
      .filter((l): l is string => l !== null);
    return linhas.length > 0 ? linhas.join('; ') : null;
  }
  return null;
}

export type Consulta = Record<string, string | number | boolean | null | undefined>;

export interface Pedido {
  consulta?: Consulta;
  corpo?: unknown;
}

export interface OpcoesCliente {
  /** URL base sem barra no fim; vazia = mesma origem. */
  baseUrl: string;
  /** `null` ou vazio: sem `Authorization` (API com `IMOVEIS_AUTH=desligada`, D122). */
  token: string | null;
  fetch?: typeof fetch;
  /** Chamado em toda resposta 401, antes de lançar o erro (volta ao `TokenGate`). */
  aoNaoAutorizar?: () => void;
}

export type Metodo = 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE';

export interface ClienteApi {
  readonly baseUrl: string;
  pedir<T>(metodo: Metodo, caminho: string, pedido?: Pedido): Promise<T>;
}

export function montarUrl(baseUrl: string, caminho: string, consulta?: Consulta): string {
  const params = new URLSearchParams();
  for (const [chave, valor] of Object.entries(consulta ?? {})) {
    if (valor !== undefined && valor !== null && valor !== '') params.set(chave, String(valor));
  }
  const qs = params.toString();
  return `${baseUrl}${caminho}${qs ? `?${qs}` : ''}`;
}

export function criarCliente(opcoes: OpcoesCliente): ClienteApi {
  const f = opcoes.fetch ?? ((...args: Parameters<typeof fetch>) => fetch(...args));

  async function pedir<T>(metodo: Metodo, caminho: string, pedido: Pedido = {}): Promise<T> {
    const cabecalhos: Record<string, string> = { Accept: 'application/json' };
    if (opcoes.token) cabecalhos.Authorization = `Bearer ${opcoes.token}`;
    const init: RequestInit = { method: metodo, headers: cabecalhos };
    if (pedido.corpo !== undefined) {
      cabecalhos['Content-Type'] = 'application/json';
      init.body = JSON.stringify(pedido.corpo);
    }
    const url = montarUrl(opcoes.baseUrl, caminho, pedido.consulta);

    let resposta: Response;
    try {
      resposta = await f(url, init);
    } catch (erro) {
      const onde = opcoes.baseUrl || 'a mesma origem';
      throw new ErroApi(0, `Não foi possível falar com a API em ${onde}.`, erro);
    }

    if (resposta.status === 401) {
      opcoes.aoNaoAutorizar?.();
      throw new ErroApi(401, 'Token ausente ou inválido.', await lerCorpo(resposta));
    }
    if (!resposta.ok) {
      const corpo = await lerCorpo(resposta);
      const detail = corpo && typeof corpo === 'object' ? (corpo as { detail?: unknown }).detail : undefined;
      const mensagem = mensagemDoDetalhe(detail) ?? `Erro ${resposta.status} da API.`;
      throw new ErroApi(resposta.status, mensagem, detail);
    }
    if (resposta.status === 204) return undefined as T;
    return (await lerCorpo(resposta)) as T;
  }

  return { baseUrl: opcoes.baseUrl, pedir };
}

async function lerCorpo(resposta: Response): Promise<unknown> {
  const texto = await resposta.text();
  if (!texto) return null;
  try {
    return JSON.parse(texto) as unknown;
  } catch {
    return texto;
  }
}
