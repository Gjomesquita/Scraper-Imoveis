// Lógica dos eventos `push` e `notificationclick` do service worker (S10, D124; `05` seção 3.3),
// separada do `sw.ts` para ser testada sem service worker. Sem globais do worker nem do DOM: o
// que o worker oferece entra por parâmetro, com tipos estruturais mínimos (este arquivo é
// verificado pelas duas configurações do TypeScript, a do app e a do service worker).

/** Conteúdo da notificação, como o servidor envia (D124, "Contrato entre servidor e front"). */
export interface ConteudoPush {
  title: string;
  body: string;
  tag?: string;
  data: { url: string; type?: string };
}

/** O pedaço de `PushMessageData` que interessa. */
export interface DadosPush {
  json(): unknown;
  text(): string;
}

export const TITULO_PADRAO = 'Imóveis';

const texto = (v: unknown): string | undefined =>
  typeof v === 'string' && v.trim() !== '' ? v : undefined;

/** Corpo cru do push: o JSON do contrato; se não for JSON, o texto vira o corpo. */
export function lerDados(dados: DadosPush | null): unknown {
  if (!dados) return null;
  try {
    return dados.json();
  } catch {
    return dados.text();
  }
}

/** Normaliza o corpo do push: campos ausentes ou inválidos ganham um padrão (`url` = `/`). */
export function lerConteudo(bruto: unknown): ConteudoPush {
  if (typeof bruto === 'string') return { title: TITULO_PADRAO, body: bruto, data: { url: '/' } };
  const obj = bruto && typeof bruto === 'object' ? (bruto as Record<string, unknown>) : {};
  const data =
    obj.data && typeof obj.data === 'object' ? (obj.data as Record<string, unknown>) : {};
  const conteudo: ConteudoPush = {
    title: texto(obj.title) ?? TITULO_PADRAO,
    body: typeof obj.body === 'string' ? obj.body : '',
    data: { url: texto(data.url) ?? '/' },
  };
  const tag = texto(obj.tag);
  if (tag) conteudo.tag = tag;
  const tipo = texto(data.type);
  if (tipo) conteudo.data.type = tipo;
  return conteudo;
}

/** Opções do `showNotification`: corpo, `tag` (substitui a anterior), `data` e ícone do app. */
export function opcoesDaNotificacao(conteudo: ConteudoPush, icone: string): NotificationOptions {
  const opcoes: NotificationOptions = { body: conteudo.body, data: conteudo.data, icon: icone };
  if (conteudo.tag) opcoes.tag = conteudo.tag;
  return opcoes;
}

function origemDe(url: string): string | null {
  try {
    return new URL(url).origin;
  } catch {
    return null;
  }
}

/**
 * URL absoluta a abrir no clique: `data.url` resolvida na origem do app. Fora da origem (ou
 * inválida) vira a raiz do app: a notificação não leva a outro site.
 */
export function urlDestino(data: unknown, origem: string): string {
  const relativa =
    data && typeof data === 'object' ? texto((data as Record<string, unknown>).url) : undefined;
  const raiz = new URL('/', origem).href;
  if (!relativa) return raiz;
  try {
    const absoluta = new URL(relativa, origem);
    return absoluta.origin === new URL(origem).origin ? absoluta.href : raiz;
  } catch {
    return raiz;
  }
}

/** O pedaço de `WindowClient` que interessa. */
export interface JanelaCliente {
  readonly url: string;
  focus(): Promise<JanelaCliente>;
  navigate(url: string): Promise<JanelaCliente | null>;
}

/** O pedaço de `Clients` que interessa. */
export interface ClientesJanela {
  matchAll(opcoes: {
    type: 'window';
    includeUncontrolled: boolean;
  }): Promise<readonly JanelaCliente[]>;
  openWindow(url: string): Promise<JanelaCliente | null>;
}

/**
 * Foca uma janela aberta do app (mesma origem, comparada com `self.location.origin` e não com
 * uma porta fixa, `05` seção 3.3) e navega para `url`; sem janela, ou se ela não puder navegar
 * (página fora do controle do service worker), abre uma nova.
 */
export async function abrirOuFocar(
  clientes: ClientesJanela,
  url: string,
  origem: string,
): Promise<void> {
  const janelas = await clientes.matchAll({ type: 'window', includeUncontrolled: true });
  const doApp = janelas.find((j) => origemDe(j.url) === origem);
  if (doApp) {
    try {
      const focada = await doApp.focus();
      if (await focada.navigate(url)) return;
    } catch {
      // segue para abrir uma janela nova
    }
  }
  await clientes.openWindow(url);
}
