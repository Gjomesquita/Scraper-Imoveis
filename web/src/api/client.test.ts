// Cliente da API sem rede (fetch simulado): ordem da URL (D115 item 3), Bearer (D29), 401 volta
// ao gate (D115 item 4) e os dois formatos de `detail` do FastAPI.
import { fetchFalso, json } from '../test/fetchFalso';
import { CHAVE_URL, type Armazenamento } from '../auth/storage';
import { criarCliente, ErroApi, mensagemDoDetalhe, montarUrl } from './client';
import { lerTodas, LIMITE_MAXIMO, marcarExclusao } from './servicos';
import { resolverUrlApi, resolverUrlPadrao } from './url';

function memoria(inicial: Record<string, string> = {}): Armazenamento {
  const dados = new Map(Object.entries(inicial));
  return {
    getItem: (k) => dados.get(k) ?? null,
    setItem: (k, v) => void dados.set(k, v),
    removeItem: (k) => void dados.delete(k),
  };
}

const configJson = (apiUrl: unknown, status = 200) =>
  fetchFalso(() => (status === 200 ? json({ apiUrl }) : new Response('não há', { status })));

describe('ordem de resolução da URL da API', () => {
  it('1º: o valor salvo no localStorage vence tudo', async () => {
    const { fetch, chamadas } = configJson('http://config:8000');
    const r = await resolverUrlApi({
      armazenamento: memoria({ [CHAVE_URL]: 'http://salva:8000/' }),
      fetch,
      envUrl: 'http://env:8000',
    });
    expect(r).toEqual({ url: 'http://salva:8000', origem: 'salva' });
    expect(chamadas).toHaveLength(0);
  });

  it('2º: /config.json, lido sem cache', async () => {
    const { fetch, chamadas } = configJson('http://config:8000/');
    const r = await resolverUrlApi({ armazenamento: memoria(), fetch, envUrl: 'http://env:8000' });
    expect(r).toEqual({ url: 'http://config:8000', origem: 'config.json' });
    expect(chamadas[0]?.url).toBe('/config.json');
    expect(fetch).toHaveBeenCalledWith('/config.json', { cache: 'no-store' });
  });

  it('3º: VITE_API_URL quando o config.json falta, está vazio ou é inválido', async () => {
    for (const f of [configJson('', 200), configJson(null, 404), configJson(42)]) {
      const r = await resolverUrlApi({
        armazenamento: memoria(),
        fetch: f.fetch,
        envUrl: 'http://env:8000',
      });
      expect(r).toEqual({ url: 'http://env:8000', origem: 'VITE_API_URL' });
    }
    const rede = fetchFalso(() => Promise.reject(new TypeError('sem rede')));
    const r = await resolverUrlPadrao({ fetch: rede.fetch, envUrl: 'http://env:8000' });
    expect(r.origem).toBe('VITE_API_URL');
  });

  it('4º: mesma origem (string vazia) quando nada foi definido', async () => {
    const { fetch } = configJson('');
    const r = await resolverUrlApi({ armazenamento: memoria(), fetch, envUrl: '' });
    expect(r).toEqual({ url: '', origem: 'mesma origem' });
  });

  it('valor salvo em branco não conta', async () => {
    const { fetch } = configJson('http://config:8000');
    const r = await resolverUrlApi({ armazenamento: memoria({ [CHAVE_URL]: '  ' }), fetch });
    expect(r.origem).toBe('config.json');
  });
});

describe('cliente', () => {
  it('manda o token como Bearer e junta a URL base com o caminho e a consulta', async () => {
    const { fetch, chamadas } = fetchFalso(() => json([]));
    const c = criarCliente({ baseUrl: 'http://api:8000', token: 'segredo', fetch });
    await c.pedir('GET', '/monitoramentos', { consulta: { limite: 10, vazio: '', nulo: null } });
    expect(chamadas[0]?.url).toBe('http://api:8000/monitoramentos?limite=10');
    expect(chamadas[0]?.cabecalhos.Authorization).toBe('Bearer segredo');
    expect(chamadas[0]?.cabecalhos['Content-Type']).toBeUndefined();
  });

  it('sem token não manda Authorization (API com a autenticação desligada, D122)', async () => {
    const { fetch, chamadas } = fetchFalso(() => json([]));
    for (const token of [null, '']) {
      await criarCliente({ baseUrl: '', token, fetch }).pedir('GET', '/verticais');
    }
    expect(chamadas.map((c) => c.cabecalhos.Authorization)).toEqual([undefined, undefined]);
  });

  it('mesma origem: caminho relativo', () => {
    expect(montarUrl('', '/verticais')).toBe('/verticais');
  });

  it('envia o corpo em JSON e devolve undefined no 204', async () => {
    const { fetch, chamadas } = fetchFalso(() => new Response(null, { status: 204 }));
    const c = criarCliente({ baseUrl: '', token: 't', fetch });
    await expect(marcarExclusao(c, 3, 9, true, 'descartado')).resolves.toBeUndefined();
    expect(chamadas[0]).toMatchObject({
      url: '/monitoramentos/3/ofertas/9/exclusao',
      metodo: 'PUT',
      corpo: { excluido: true, motivo: 'descartado' },
    });
    expect(chamadas[0]?.cabecalhos['Content-Type']).toBe('application/json');
  });

  it('401 chama o retorno ao gate e lança ErroApi', async () => {
    const { fetch } = fetchFalso(() => json({ detail: 'token ausente ou inválido' }, 401));
    const aoNaoAutorizar = vi.fn();
    const c = criarCliente({ baseUrl: '', token: 'errado', fetch, aoNaoAutorizar });
    const erro = await c.pedir('GET', '/verticais').catch((e: unknown) => e);
    expect(erro).toBeInstanceOf(ErroApi);
    expect((erro as ErroApi).status).toBe(401);
    expect(aoNaoAutorizar).toHaveBeenCalledTimes(1);
  });

  it('outros erros não voltam ao gate', async () => {
    const { fetch } = fetchFalso(() => json({ detail: 'já está rodando' }, 409));
    const aoNaoAutorizar = vi.fn();
    const c = criarCliente({ baseUrl: '', token: 't', fetch, aoNaoAutorizar });
    await expect(c.pedir('POST', '/monitoramentos/1/executar')).rejects.toMatchObject({
      status: 409,
      message: 'já está rodando',
    });
    expect(aoNaoAutorizar).not.toHaveBeenCalled();
  });

  it('detail em texto (HTTPException, ParamsError) vira a mensagem', async () => {
    const { fetch } = fetchFalso(() =>
      json({ detail: 'tipo terreno só existe com finalidade venda (D92), recebeu aluguel' }, 422),
    );
    const c = criarCliente({ baseUrl: '', token: 't', fetch });
    await expect(c.pedir('POST', '/monitoramentos', { corpo: {} })).rejects.toMatchObject({
      status: 422,
      message: 'tipo terreno só existe com finalidade venda (D92), recebeu aluguel',
    });
  });

  it('detail em lista (422 de validação) vira uma linha por erro, sem o prefixo body', async () => {
    const detail = [
      { loc: ['body', 'titulo'], msg: 'Field required', type: 'missing' },
      { loc: ['body', 'opcoes', 'sumico_apos'], msg: 'Input should be a valid integer', type: 'int_parsing' },
    ];
    const { fetch } = fetchFalso(() => json({ detail }, 422));
    const c = criarCliente({ baseUrl: '', token: 't', fetch });
    const erro = (await c.pedir('POST', '/monitoramentos', { corpo: {} }).catch((e: unknown) => e)) as ErroApi;
    expect(erro.status).toBe(422);
    expect(erro.message).toBe(
      'titulo: Field required; opcoes.sumico_apos: Input should be a valid integer',
    );
    expect(erro.detalhe).toEqual(detail);
  });

  it('sem detail legível, mensagem com o status', async () => {
    const { fetch } = fetchFalso(() => new Response('<html>erro</html>', { status: 500 }));
    const c = criarCliente({ baseUrl: '', token: 't', fetch });
    await expect(c.pedir('GET', '/verticais')).rejects.toMatchObject({
      status: 500,
      message: 'Erro 500 da API.',
    });
  });

  it('falha de rede vira ErroApi com status 0', async () => {
    const { fetch } = fetchFalso(() => Promise.reject(new TypeError('Failed to fetch')));
    const c = criarCliente({ baseUrl: 'http://api:8000', token: 't', fetch });
    await expect(c.pedir('GET', '/verticais')).rejects.toMatchObject({
      status: 0,
      message: 'Não foi possível falar com a API em http://api:8000.',
    });
  });

  it('mensagemDoDetalhe ignora formatos desconhecidos', () => {
    expect(mensagemDoDetalhe(undefined)).toBeNull();
    expect(mensagemDoDetalhe({ x: 1 })).toBeNull();
    expect(mensagemDoDetalhe([])).toBeNull();
    expect(mensagemDoDetalhe([{ msg: 'sem local' }])).toBe('sem local');
  });
});

describe('lerTodas', () => {
  it('lê página por página até vir uma menor que o limite', async () => {
    const total = LIMITE_MAXIMO + 3;
    const { fetch, chamadas } = fetchFalso(({ url }) => {
      const q = new URL(url, 'http://x').searchParams;
      const desloc = Number(q.get('deslocamento'));
      const limite = Number(q.get('limite'));
      const n = Math.max(0, Math.min(limite, total - desloc));
      return json(Array.from({ length: n }, (_, i) => desloc + i));
    });
    const c = criarCliente({ baseUrl: '', token: 't', fetch });
    const todas = await lerTodas<number>(c, '/monitoramentos/1/ofertas', { incluir_excluidos: true });
    expect(todas).toHaveLength(total);
    expect(chamadas.map((ch) => ch.url)).toEqual([
      `/monitoramentos/1/ofertas?incluir_excluidos=true&limite=${LIMITE_MAXIMO}&deslocamento=0`,
      `/monitoramentos/1/ofertas?incluir_excluidos=true&limite=${LIMITE_MAXIMO}&deslocamento=${LIMITE_MAXIMO}`,
    ]);
  });
});
