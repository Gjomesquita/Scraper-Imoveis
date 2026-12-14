// Lógica dos handlers `push` e `notificationclick` do service worker (D124, contrato; `05`
// seção 3.3), sem service worker: dados do push e clientes de janela falsos.
import {
  TITULO_PADRAO,
  abrirOuFocar,
  lerConteudo,
  lerDados,
  opcoesDaNotificacao,
  urlDestino,
  type ClientesJanela,
  type JanelaCliente,
} from './notificacoes';

const ORIGEM = 'https://app.teste';

describe('evento push', () => {
  it('lê o JSON do contrato e monta as opções com tag, data e ícone', () => {
    const corpo = {
      title: '3 novidades em "Casas"',
      body: '2 novos, 1 queda de preço',
      tag: 'mon-7',
      data: { url: '/?monitoramento=7', type: 'novidades' },
    };
    const conteudo = lerConteudo(lerDados({ json: () => corpo, text: () => '' }));
    expect(conteudo).toEqual(corpo);
    expect(opcoesDaNotificacao(conteudo, `${ORIGEM}/pwa-192x192.png`)).toEqual({
      body: '2 novos, 1 queda de preço',
      tag: 'mon-7',
      data: { url: '/?monitoramento=7', type: 'novidades' },
      icon: `${ORIGEM}/pwa-192x192.png`,
    });
  });

  it('corpo que não é JSON vira o texto da notificação', () => {
    const dados = {
      json: () => {
        throw new SyntaxError('não é JSON');
      },
      text: () => 'olá',
    };
    expect(lerConteudo(lerDados(dados))).toEqual({
      title: TITULO_PADRAO,
      body: 'olá',
      data: { url: '/' },
    });
  });

  it('sem dados ou com campos inválidos usa os padrões e não põe tag', () => {
    expect(lerConteudo(lerDados(null))).toEqual({ title: TITULO_PADRAO, body: '', data: { url: '/' } });
    const conteudo = lerConteudo({ title: '', body: 5, tag: 3, data: { url: 9 } });
    expect(conteudo).toEqual({ title: TITULO_PADRAO, body: '', data: { url: '/' } });
    expect(opcoesDaNotificacao(conteudo, 'i.png')).not.toHaveProperty('tag');
  });
});

describe('urlDestino', () => {
  it('resolve data.url na origem do app', () => {
    expect(urlDestino({ url: '/?monitoramento=7' }, ORIGEM)).toBe(`${ORIGEM}/?monitoramento=7`);
    expect(urlDestino({ url: '/', type: 'teste' }, ORIGEM)).toBe(`${ORIGEM}/`);
  });

  it('sem url, inválida ou de outra origem vai para a raiz do app', () => {
    expect(urlDestino(undefined, ORIGEM)).toBe(`${ORIGEM}/`);
    expect(urlDestino({}, ORIGEM)).toBe(`${ORIGEM}/`);
    expect(urlDestino({ url: 'https://outro.site/x' }, ORIGEM)).toBe(`${ORIGEM}/`);
    expect(urlDestino({ url: 'http://[' }, ORIGEM)).toBe(`${ORIGEM}/`);
  });
});

describe('evento notificationclick', () => {
  function janela(url: string, navega = true) {
    const j: JanelaCliente & { focus: ReturnType<typeof vi.fn>; navigate: ReturnType<typeof vi.fn> } = {
      url,
      focus: vi.fn(async () => j),
      navigate: vi.fn(async () => (navega ? j : null)),
    };
    return j;
  }
  function clientes(janelas: JanelaCliente[]) {
    const c = {
      matchAll: vi.fn(async () => janelas),
      openWindow: vi.fn(async () => null),
    };
    return c satisfies ClientesJanela;
  }
  const destino = `${ORIGEM}/?monitoramento=7`;

  it('foca a janela aberta do app e navega para a url', async () => {
    const outra = janela('https://outro.site/');
    const doApp = janela(`${ORIGEM}/`);
    const c = clientes([outra, doApp]);
    await abrirOuFocar(c, destino, ORIGEM);
    expect(c.matchAll).toHaveBeenCalledWith({ type: 'window', includeUncontrolled: true });
    expect(outra.focus).not.toHaveBeenCalled();
    expect(doApp.focus).toHaveBeenCalled();
    expect(doApp.navigate).toHaveBeenCalledWith(destino);
    expect(c.openWindow).not.toHaveBeenCalled();
  });

  it('sem janela do app, abre uma nova', async () => {
    const c = clientes([janela('https://outro.site/')]);
    await abrirOuFocar(c, destino, ORIGEM);
    expect(c.openWindow).toHaveBeenCalledWith(destino);
  });

  it('janela que não navega (fora do controle do service worker): abre uma nova', async () => {
    const doApp = janela(`${ORIGEM}/`, false);
    const c = clientes([doApp]);
    await abrirOuFocar(c, destino, ORIGEM);
    expect(doApp.navigate).toHaveBeenCalledWith(destino);
    expect(c.openWindow).toHaveBeenCalledWith(destino);
  });

  it('erro ao focar ou navegar também cai em abrir uma nova', async () => {
    const doApp = janela(`${ORIGEM}/`);
    doApp.navigate.mockRejectedValueOnce(new TypeError('não controlada'));
    const c = clientes([doApp]);
    await abrirOuFocar(c, destino, ORIGEM);
    expect(c.openWindow).toHaveBeenCalledWith(destino);
  });
});
