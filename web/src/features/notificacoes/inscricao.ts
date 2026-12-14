// Inscrição de push no navegador (S10, D124; `05` seções 3.2 e 3.3, `notificationService.js`
// adaptado): estado, ativar e desativar. O ambiente do navegador (service worker, PushManager,
// Notification, contexto seguro) entra por parâmetro, para os testes usarem versões falsas.
import type { ClienteApi } from '../../api/client';
import { obterChavePush, registrarAssinatura, removerAssinatura } from '../../api/push';

/** O pedaço de `PushSubscription` que o app usa. */
export interface InscricaoPush {
  readonly endpoint: string;
  readonly options: { readonly applicationServerKey: ArrayBuffer | null };
  toJSON(): PushSubscriptionJSON;
  unsubscribe(): Promise<boolean>;
}

export interface GerentePush {
  getSubscription(): Promise<InscricaoPush | null>;
  subscribe(opcoes: {
    userVisibleOnly: boolean;
    applicationServerKey: Uint8Array<ArrayBuffer>;
  }): Promise<InscricaoPush>;
}

export interface ContainerServiceWorker {
  getRegistration(): Promise<{ readonly pushManager: GerentePush } | undefined>;
  addEventListener?(tipo: 'controllerchange', ouvinte: () => void): void;
  removeEventListener?(tipo: 'controllerchange', ouvinte: () => void): void;
}

export interface PermissaoNotificacao {
  readonly permission: NotificationPermission;
  requestPermission(): Promise<NotificationPermission>;
}

/** O que o navegador oferece; `undefined` = não existe. */
export interface AmbientePush {
  /** `isSecureContext`: HTTPS, `localhost` ou `127.0.0.1` (`05` seção 3.2). */
  seguro: boolean;
  serviceWorker?: ContainerServiceWorker;
  temPushManager: boolean;
  notificacao?: PermissaoNotificacao;
  userAgent: string | null;
}

export function ambienteDoNavegador(): AmbientePush {
  return {
    seguro: window.isSecureContext === true,
    serviceWorker: 'serviceWorker' in navigator ? navigator.serviceWorker : undefined,
    temPushManager: 'PushManager' in window,
    notificacao: typeof Notification === 'undefined' ? undefined : Notification,
    userAgent: navigator.userAgent || null,
  };
}

export type EstadoPush =
  | { tipo: 'nao_suportado'; motivo: string }
  | { tipo: 'bloqueado' }
  | { tipo: 'desativado' }
  | { tipo: 'ativado' };

export const MOTIVO_INSEGURO =
  'As notificações exigem o app em HTTPS ou em localhost (contexto seguro).';
export const MOTIVO_SEM_API =
  'Este navegador não oferece notificações push. No iPhone e no iPad, adicione o app à Tela de ' +
  'Início e abra-o por lá.';
export const MOTIVO_SEM_SW =
  'O service worker do app não está ativo. Recarregue a página; no modo de desenvolvimento ele ' +
  'não é registrado (use o build: npm run build e npm run preview).';

/** Erro do fluxo de push com mensagem para mostrar ao usuário. */
export class ErroPush extends Error {
  constructor(mensagem: string) {
    super(mensagem);
    this.name = 'ErroPush';
  }
}

/** Motivo de não haver push, ou `null` se as APIs existem. */
function motivoSemSuporte(amb: AmbientePush): string | null {
  if (!amb.seguro) return MOTIVO_INSEGURO;
  if (!amb.serviceWorker || !amb.temPushManager || !amb.notificacao) return MOTIVO_SEM_API;
  return null;
}

async function gerente(amb: AmbientePush): Promise<GerentePush | null> {
  const registro = await amb.serviceWorker?.getRegistration();
  return registro?.pushManager ?? null;
}

/** Estado atual, sem pedir nada ao usuário. */
export async function lerEstado(amb: AmbientePush): Promise<EstadoPush> {
  const motivo = motivoSemSuporte(amb);
  if (motivo) return { tipo: 'nao_suportado', motivo };
  if (amb.notificacao?.permission === 'denied') return { tipo: 'bloqueado' };
  const pm = await gerente(amb);
  if (!pm) return { tipo: 'nao_suportado', motivo: MOTIVO_SEM_SW };
  if (amb.notificacao?.permission !== 'granted') return { tipo: 'desativado' };
  return (await pm.getSubscription()) ? { tipo: 'ativado' } : { tipo: 'desativado' };
}

/** Chave VAPID pública em base64url (D124) para os bytes que o `subscribe` aceita. */
export function base64UrlParaBytes(texto: string): Uint8Array<ArrayBuffer> {
  const base64 = texto.replace(/-/g, '+').replace(/_/g, '/');
  const completo = base64 + '='.repeat((4 - (base64.length % 4)) % 4);
  const binario = atob(completo);
  const bytes = new Uint8Array(binario.length);
  for (let i = 0; i < binario.length; i++) bytes[i] = binario.charCodeAt(i);
  return bytes;
}

function mesmosBytes(a: ArrayBuffer | null, b: Uint8Array): boolean {
  if (!a || a.byteLength !== b.byteLength) return false;
  const va = new Uint8Array(a);
  return va.every((v, i) => v === b[i]);
}

function corpoDaAssinatura(inscricao: InscricaoPush, userAgent: string | null) {
  const json = inscricao.toJSON();
  const p256dh = json.keys?.p256dh;
  const auth = json.keys?.auth;
  if (!p256dh || !auth) throw new ErroPush('O navegador devolveu uma inscrição sem chaves.');
  return { endpoint: json.endpoint ?? inscricao.endpoint, keys: { p256dh, auth }, user_agent: userAgent };
}

/**
 * Ativa: pede a permissão (só aqui, no clique: o iOS exige gesto do usuário, `05` seção 3.2),
 * busca a chave em `GET /push/chave`, assina e envia em `POST /push/assinaturas` (D124). Uma
 * inscrição antiga com outra chave é cancelada e trocada. Devolve o estado final.
 */
export async function ativar(cliente: ClienteApi, amb: AmbientePush): Promise<EstadoPush> {
  const motivo = motivoSemSuporte(amb);
  if (motivo) return { tipo: 'nao_suportado', motivo };
  const permissao = await amb.notificacao?.requestPermission();
  if (permissao === 'denied') return { tipo: 'bloqueado' };
  if (permissao !== 'granted') throw new ErroPush('A permissão para notificações não foi concedida.');

  const { chave_publica } = await obterChavePush(cliente);
  const chave = base64UrlParaBytes(chave_publica);

  const pm = await gerente(amb);
  if (!pm) return { tipo: 'nao_suportado', motivo: MOTIVO_SEM_SW };

  let inscricao = await pm.getSubscription();
  if (inscricao && !mesmosBytes(inscricao.options.applicationServerKey, chave)) {
    const antigo = inscricao.endpoint;
    await inscricao.unsubscribe();
    inscricao = null;
    // A inscrição velha morreu no navegador; avisar o servidor é cortesia (o 404/410 do serviço
    // de push também a desativaria, D124 item 8).
    await removerAssinatura(cliente, antigo).catch(() => undefined);
  }
  inscricao ??= await pm.subscribe({ userVisibleOnly: true, applicationServerKey: chave });

  try {
    await registrarAssinatura(cliente, corpoDaAssinatura(inscricao, amb.userAgent));
  } catch (erro) {
    // Sem registro no servidor, a inscrição não recebe nada: desfaz para o botão voltar a
    // "Ativar" e a próxima tentativa refazer o fluxo inteiro.
    await inscricao.unsubscribe().catch(() => false);
    throw erro;
  }
  return { tipo: 'ativado' };
}

/** Desativa: cancela no navegador e chama `DELETE /push/assinaturas` (D124). */
export async function desativar(cliente: ClienteApi, amb: AmbientePush): Promise<EstadoPush> {
  const pm = await gerente(amb);
  const inscricao = await pm?.getSubscription();
  if (inscricao) {
    const endpoint = inscricao.endpoint;
    await inscricao.unsubscribe();
    await removerAssinatura(cliente, endpoint);
  }
  return lerEstado(amb);
}
