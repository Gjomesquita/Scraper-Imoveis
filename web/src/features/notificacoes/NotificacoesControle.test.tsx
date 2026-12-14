// Controle de notificações push (S10, D124): estados, ativar (permissão → chave → assinatura →
// POST), desativar, teste e erros. Navegador falso (service worker, PushManager, Notification) e
// fetch simulado, sem rede.
import { fireEvent, screen, waitFor } from '@testing-library/react';

import { criarCliente } from '../../api/client';
import { SessaoContexto, type Sessao } from '../../auth/sessao';
import { fetchFalso, json, type Chamada } from '../../test/fetchFalso';
import { renderizar } from '../../test/render';
import {
  MOTIVO_INSEGURO,
  MOTIVO_SEM_API,
  MOTIVO_SEM_SW,
  ativar,
  base64UrlParaBytes,
  type AmbientePush,
  type GerentePush,
  type InscricaoPush,
} from './inscricao';
import { NotificacoesControle } from './NotificacoesControle';

const API = 'http://api.teste:8000';
const UA = 'Navegador de teste';

/** Bytes de uma chave pública P-256 não comprimida (65 bytes) e o base64url dela. */
function chave(semente: number) {
  const bytes = Uint8Array.from({ length: 65 }, (_, i) => (i === 0 ? 4 : (i * semente) % 256));
  const b64 = btoa(String.fromCharCode(...bytes))
    .replace(/\+/g, '-')
    .replace(/\//g, '_')
    .replace(/=+$/, '');
  return { bytes, b64 };
}
const CHAVE = chave(7);
const CHAVE_VELHA = chave(13);

class InscricaoFalsa implements InscricaoPush {
  readonly options: { applicationServerKey: ArrayBuffer | null };
  readonly unsubscribe = vi.fn(async () => {
    if (this.gerente.atual === this) this.gerente.atual = null;
    return true;
  });

  readonly endpoint: string;
  private readonly gerente: GerenteFalso;

  constructor(endpoint: string, chaveBytes: Uint8Array, gerente: GerenteFalso) {
    this.endpoint = endpoint;
    this.gerente = gerente;
    this.options = { applicationServerKey: chaveBytes.slice().buffer };
  }

  toJSON(): PushSubscriptionJSON {
    return {
      endpoint: this.endpoint,
      expirationTime: null,
      keys: { p256dh: `p256dh-${this.endpoint}`, auth: `auth-${this.endpoint}` },
    };
  }
}

class GerenteFalso implements GerentePush {
  atual: InscricaoFalsa | null = null;
  readonly subscribe = vi.fn(
    async (o: { userVisibleOnly: boolean; applicationServerKey: Uint8Array<ArrayBuffer> }) => {
      this.registro.push('subscribe');
      this.atual = new InscricaoFalsa('https://push.teste/nova', o.applicationServerKey, this);
      return this.atual;
    },
  );

  private readonly registro: string[];

  constructor(registro: string[]) {
    this.registro = registro;
  }

  async getSubscription() {
    return this.atual;
  }
}

interface OpcoesAmbiente {
  seguro?: boolean;
  semPushManager?: boolean;
  semRegistro?: boolean;
  permissao?: NotificationPermission;
  respostaPermissao?: NotificationPermission;
  inscrita?: Uint8Array;
}

function ambienteFalso(o: OpcoesAmbiente = {}) {
  const registro: string[] = [];
  const gerente = new GerenteFalso(registro);
  if (o.inscrita) gerente.atual = new InscricaoFalsa('https://push.teste/velha', o.inscrita, gerente);
  const notificacao = {
    permission: o.permissao ?? 'default',
    requestPermission: vi.fn(async () => {
      registro.push('permissao');
      notificacao.permission = o.respostaPermissao ?? 'granted';
      return notificacao.permission;
    }),
  };
  const amb: AmbientePush = {
    seguro: o.seguro ?? true,
    serviceWorker: {
      getRegistration: async () => (o.semRegistro ? undefined : { pushManager: gerente }),
    },
    temPushManager: !o.semPushManager,
    notificacao,
    userAgent: UA,
  };
  return { amb, gerente, notificacao, registro };
}

function api(responder: (c: Chamada) => Response, registro: string[] = []) {
  const falso = fetchFalso((c) => {
    registro.push(`${c.metodo} ${c.url.replace(API, '')}`);
    return responder(c);
  });
  const sessao: Sessao = {
    cliente: criarCliente({ baseUrl: API, token: 'tok', fetch: falso.fetch }),
    autenticacao: 'token',
    sair: () => {},
  };
  return { ...falso, sessao };
}

const respostasPadrao = (c: Chamada): Response => {
  if (c.url === `${API}/push/chave`) return json({ chave_publica: CHAVE.b64 });
  if (c.url === `${API}/push/assinaturas` && c.metodo === 'POST') return json({}, 201);
  if (c.url === `${API}/push/assinaturas` && c.metodo === 'DELETE') return new Response(null, { status: 204 });
  if (c.url === `${API}/push/teste`) return json({ enviadas: 1, falhas: 0 });
  return json({ detail: 'rota inesperada' }, 404);
};

function montar(amb: AmbientePush, sessao: Sessao) {
  renderizar(
    <SessaoContexto.Provider value={sessao}>
      <NotificacoesControle ambiente={amb} />
    </SessaoContexto.Provider>,
  );
}

describe('base64UrlParaBytes', () => {
  it('decodifica base64url sem preenchimento', () => {
    expect(Array.from(base64UrlParaBytes(CHAVE.b64))).toEqual(Array.from(CHAVE.bytes));
    expect(Array.from(base64UrlParaBytes('-_8'))).toEqual([251, 255]);
  });
});

describe('estados do controle', () => {
  it('fora de contexto seguro: indisponível, sem botões', async () => {
    const { amb } = ambienteFalso({ seguro: false });
    montar(amb, api(respostasPadrao).sessao);
    expect(await screen.findByText(MOTIVO_INSEGURO)).toBeInTheDocument();
    expect(screen.getByText('Indisponíveis')).toBeInTheDocument();
    expect(screen.queryByRole('button')).not.toBeInTheDocument();
  });

  it('sem PushManager: indisponível com a dica do iOS', async () => {
    const { amb } = ambienteFalso({ semPushManager: true });
    montar(amb, api(respostasPadrao).sessao);
    expect(await screen.findByText(MOTIVO_SEM_API)).toBeInTheDocument();
  });

  it('sem service worker no navegador: indisponível', async () => {
    const { amb } = ambienteFalso();
    montar({ ...amb, serviceWorker: undefined }, api(respostasPadrao).sessao);
    expect(await screen.findByText(MOTIVO_SEM_API)).toBeInTheDocument();
  });

  it('service worker não registrado: indisponível com o motivo', async () => {
    const { amb } = ambienteFalso({ semRegistro: true });
    montar(amb, api(respostasPadrao).sessao);
    expect(await screen.findByText(MOTIVO_SEM_SW)).toBeInTheDocument();
  });

  it('permissão negada: bloqueadas, sem botão de ativar', async () => {
    const { amb } = ambienteFalso({ permissao: 'denied' });
    montar(amb, api(respostasPadrao).sessao);
    expect(await screen.findByText('Bloqueadas')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Ativar notificações' })).not.toBeInTheDocument();
  });

  it('sem inscrição: desativadas, e a permissão não é pedida sem clique', async () => {
    const { amb, notificacao } = ambienteFalso({ permissao: 'granted' });
    const { sessao, chamadas } = api(respostasPadrao);
    montar(amb, sessao);
    expect(await screen.findByRole('button', { name: 'Ativar notificações' })).toBeInTheDocument();
    expect(screen.getByText('Desativadas')).toBeInTheDocument();
    expect(notificacao.requestPermission).not.toHaveBeenCalled();
    expect(chamadas).toHaveLength(0);
  });

  it('com permissão e inscrição: ativadas, com teste e desativar', async () => {
    const { amb } = ambienteFalso({ permissao: 'granted', inscrita: CHAVE.bytes });
    montar(amb, api(respostasPadrao).sessao);
    expect(await screen.findByText('Ativadas')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Enviar teste' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Desativar' })).toBeInTheDocument();
  });
});

describe('ativar', () => {
  it('permissão → chave → assinatura → POST, e mostra ativadas', async () => {
    const { amb, gerente, registro } = ambienteFalso();
    const { sessao, chamadas } = api(respostasPadrao, registro);
    montar(amb, sessao);
    fireEvent.click(await screen.findByRole('button', { name: 'Ativar notificações' }));

    expect(await screen.findByText('Ativadas')).toBeInTheDocument();
    expect(screen.getByText('Notificações ativadas.')).toBeInTheDocument();
    expect(registro).toEqual([
      'permissao',
      'GET /push/chave',
      'subscribe',
      'POST /push/assinaturas',
    ]);
    const opcoes = gerente.subscribe.mock.calls[0]?.[0];
    expect(opcoes?.userVisibleOnly).toBe(true);
    expect(Array.from(opcoes?.applicationServerKey ?? [])).toEqual(Array.from(CHAVE.bytes));
    const post = chamadas.find((c) => c.metodo === 'POST');
    expect(post?.corpo).toEqual({
      endpoint: 'https://push.teste/nova',
      keys: { p256dh: 'p256dh-https://push.teste/nova', auth: 'auth-https://push.teste/nova' },
      user_agent: UA,
    });
    expect(post?.cabecalhos.Authorization).toBe('Bearer tok');
  });

  it('inscrição antiga com outra chave é cancelada e trocada', async () => {
    const { amb, gerente, registro } = ambienteFalso({ permissao: 'granted', inscrita: CHAVE_VELHA.bytes });
    const velha = gerente.atual;
    const { sessao, chamadas } = api(respostasPadrao, registro);
    expect(await ativar(sessao.cliente, amb)).toEqual({ tipo: 'ativado' });

    expect(velha?.unsubscribe).toHaveBeenCalled();
    expect(chamadas.find((c) => c.metodo === 'DELETE')?.corpo).toEqual({
      endpoint: 'https://push.teste/velha',
    });
    expect(gerente.subscribe).toHaveBeenCalledTimes(1);
    expect(gerente.atual?.endpoint).toBe('https://push.teste/nova');
    expect((chamadas.find((c) => c.metodo === 'POST')?.corpo as { endpoint: string }).endpoint).toBe(
      'https://push.teste/nova',
    );
    expect(registro.indexOf('subscribe')).toBeLessThan(registro.indexOf('POST /push/assinaturas'));
  });

  it('inscrição com a mesma chave é reaproveitada e reenviada', async () => {
    const { amb, gerente } = ambienteFalso({ permissao: 'granted', inscrita: CHAVE.bytes });
    const { sessao, chamadas } = api(respostasPadrao);
    expect(await ativar(sessao.cliente, amb)).toEqual({ tipo: 'ativado' });
    expect(gerente.subscribe).not.toHaveBeenCalled();
    expect(chamadas.map((c) => `${c.metodo} ${c.url}`)).toEqual([
      `GET ${API}/push/chave`,
      `POST ${API}/push/assinaturas`,
    ]);
    expect((chamadas[1]?.corpo as { endpoint: string }).endpoint).toBe('https://push.teste/velha');
  });

  it('503 da chave: mostra o erro do servidor e não assina', async () => {
    const { amb, gerente } = ambienteFalso();
    const { sessao } = api((c) =>
      c.url === `${API}/push/chave`
        ? json({ detail: 'push desligado: falta IMOVEIS_VAPID_PRIVATE_KEY' }, 503)
        : respostasPadrao(c),
    );
    montar(amb, sessao);
    fireEvent.click(await screen.findByRole('button', { name: 'Ativar notificações' }));
    expect(
      await screen.findByText(
        'Não foi possível ativar: push desligado: falta IMOVEIS_VAPID_PRIVATE_KEY',
      ),
    ).toBeInTheDocument();
    expect(gerente.subscribe).not.toHaveBeenCalled();
    expect(screen.getByText('Desativadas')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Ativar notificações' })).toBeInTheDocument();
  });

  it('permissão negada no pedido: bloqueadas, sem chamar a API', async () => {
    const { amb } = ambienteFalso({ respostaPermissao: 'denied' });
    const { sessao, chamadas } = api(respostasPadrao);
    montar(amb, sessao);
    fireEvent.click(await screen.findByRole('button', { name: 'Ativar notificações' }));
    expect(await screen.findByText('Bloqueadas')).toBeInTheDocument();
    expect(chamadas).toHaveLength(0);
  });

  it('permissão sem resposta (janela fechada): avisa e segue desativada', async () => {
    const { amb } = ambienteFalso({ respostaPermissao: 'default' });
    const { sessao, chamadas } = api(respostasPadrao);
    montar(amb, sessao);
    fireEvent.click(await screen.findByRole('button', { name: 'Ativar notificações' }));
    expect(
      await screen.findByText(
        'Não foi possível ativar: A permissão para notificações não foi concedida.',
      ),
    ).toBeInTheDocument();
    expect(screen.getByText('Desativadas')).toBeInTheDocument();
    expect(chamadas).toHaveLength(0);
  });

  it('falha no POST desfaz a inscrição do navegador', async () => {
    const { amb, gerente } = ambienteFalso();
    const { sessao } = api((c) =>
      c.metodo === 'POST' ? json({ detail: 'falhou' }, 500) : respostasPadrao(c),
    );
    montar(amb, sessao);
    fireEvent.click(await screen.findByRole('button', { name: 'Ativar notificações' }));
    expect(await screen.findByText('Não foi possível ativar: falhou')).toBeInTheDocument();
    expect(gerente.atual).toBeNull();
    expect(screen.getByText('Desativadas')).toBeInTheDocument();
  });
});

describe('desativar e teste', () => {
  it('desativar cancela no navegador e chama DELETE com o endpoint', async () => {
    const { amb, gerente } = ambienteFalso({ permissao: 'granted', inscrita: CHAVE.bytes });
    const inscricao = gerente.atual;
    const { sessao, chamadas } = api(respostasPadrao);
    montar(amb, sessao);
    fireEvent.click(await screen.findByRole('button', { name: 'Desativar' }));
    expect(await screen.findByText('Desativadas')).toBeInTheDocument();
    expect(inscricao?.unsubscribe).toHaveBeenCalled();
    expect(chamadas).toHaveLength(1);
    expect(chamadas[0]).toMatchObject({
      metodo: 'DELETE',
      url: `${API}/push/assinaturas`,
      corpo: { endpoint: 'https://push.teste/velha' },
    });
  });

  it('enviar teste mostra quantas foram enviadas', async () => {
    const { amb } = ambienteFalso({ permissao: 'granted', inscrita: CHAVE.bytes });
    const { sessao, chamadas } = api(respostasPadrao);
    montar(amb, sessao);
    fireEvent.click(await screen.findByRole('button', { name: 'Enviar teste' }));
    expect(await screen.findByText('Teste: 1 enviada(s), 0 falha(s).')).toBeInTheDocument();
    expect(chamadas[0]).toMatchObject({ metodo: 'POST', url: `${API}/push/teste` });
  });

  it('teste com 503 mostra o erro', async () => {
    const { amb } = ambienteFalso({ permissao: 'granted', inscrita: CHAVE.bytes });
    const { sessao } = api(() => json({ detail: 'sem chave VAPID' }, 503));
    montar(amb, sessao);
    fireEvent.click(await screen.findByRole('button', { name: 'Enviar teste' }));
    expect(
      await screen.findByText('Não foi possível enviar o teste: sem chave VAPID'),
    ).toBeInTheDocument();
    await waitFor(() => expect(screen.getByText('Ativadas')).toBeInTheDocument());
  });
});
