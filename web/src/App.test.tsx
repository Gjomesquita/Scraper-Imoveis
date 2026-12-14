// Fluxo do TokenGate (D115 itens 3 e 4): sem token, o gate; com token aceito, o painel; um 401
// em qualquer chamada apaga o token e volta ao gate. Com a autenticação desligada no /health, o
// app entra sem token (D122). fetch simulado, sem rede.
import { fireEvent, screen, waitFor } from '@testing-library/react';

import { App } from './App';
import { CHAVE_TOKEN, CHAVE_URL } from './auth/storage';
import { entrada } from './test/campos';
import { fetchFalso, json, type Chamada } from './test/fetchFalso';
import { renderizar } from './test/render';

const API = 'http://api.teste:8000';

function stubApi(responder: (c: Chamada) => Response) {
  const falso = fetchFalso((c) => {
    if (c.url === '/config.json') return json({ apiUrl: API });
    return responder(c);
  });
  vi.stubGlobal('fetch', falso.fetch);
  return falso;
}

const comToken = (c: Chamada, token: string) => c.cabecalhos.Authorization === `Bearer ${token}`;
const saude = (autenticacao: 'token' | 'desligada') =>
  json({ status: 'ok', agendador: true, autenticacao });

afterEach(() => {
  vi.unstubAllGlobals();
  localStorage.clear();
  window.history.replaceState(null, '', '/');
});

describe('App', () => {
  it('sem token mostra o TokenGate com a URL do config.json', async () => {
    stubApi(() => json([]));
    renderizar(<App />);
    expect(
      await screen.findByRole('heading', { level: 1, name: 'Scraper Searcher — Imóveis' }),
    ).toBeInTheDocument();
    expect(entrada('URL da API').value).toBe(API);
    expect(entrada('Token')).toBeInTheDocument();
  });

  it('token aceito: guarda o token, não salva a URL padrão e abre o painel', async () => {
    const { chamadas } = stubApi((c) => {
      if (!comToken(c, 'certo')) return json({ detail: 'token ausente ou inválido' }, 401);
      return json([]);
    });
    renderizar(<App />);
    fireEvent.change(await screen.findByLabelText(/Token/), { target: { value: 'errado' } });
    fireEvent.click(screen.getByRole('button', { name: 'Entrar' }));
    expect(await screen.findByText('A API recusou o token (401).')).toBeInTheDocument();
    expect(localStorage.getItem(CHAVE_TOKEN)).toBeNull();

    fireEvent.change(screen.getByLabelText(/Token/), { target: { value: 'certo' } });
    fireEvent.click(screen.getByRole('button', { name: 'Entrar' }));
    expect(await screen.findByRole('heading', { name: 'Monitoramentos' })).toBeInTheDocument();
    expect(localStorage.getItem(CHAVE_TOKEN)).toBe('certo');
    expect(localStorage.getItem(CHAVE_URL)).toBeNull();
    expect(chamadas.some((c) => c.url === `${API}/verticais`)).toBe(true);
    expect(chamadas.some((c) => c.url.startsWith(`${API}/monitoramentos?`))).toBe(true);
  });

  it('URL diferente da padrão fica salva no localStorage', async () => {
    const outra = 'http://outra:9000';
    stubApi(() => json([]));
    renderizar(<App />);
    fireEvent.change(await screen.findByLabelText(/URL da API/), { target: { value: `${outra}/` } });
    fireEvent.change(screen.getByLabelText(/Token/), { target: { value: 'tok' } });
    fireEvent.click(screen.getByRole('button', { name: 'Entrar' }));
    await screen.findByRole('heading', { name: 'Monitoramentos' });
    expect(localStorage.getItem(CHAVE_URL)).toBe(outra);
  });

  it('401 numa chamada do painel apaga o token e volta ao gate com aviso', async () => {
    localStorage.setItem(CHAVE_TOKEN, 'antigo');
    stubApi(() => json({ detail: 'token ausente ou inválido' }, 401));
    renderizar(<App />);
    expect(await screen.findByText(/A API recusou o token \(401\)/)).toBeInTheDocument();
    await waitFor(() => expect(localStorage.getItem(CHAVE_TOKEN)).toBeNull());
    expect(entrada('Token').value).toBe('');
  });

  it('modo token: entrar com o token vazio pede o token no campo', async () => {
    stubApi((c) => (c.url === `${API}/health` ? saude('token') : json([])));
    renderizar(<App />);
    fireEvent.click(await screen.findByRole('button', { name: 'Entrar' }));
    expect(await screen.findByText('Informe o token')).toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: 'Monitoramentos' })).not.toBeInTheDocument();
  });

  describe('autenticação desligada (D122)', () => {
    it('entra direto, sem gate e sem Authorization, e mostra "Trocar API"', async () => {
      const { chamadas } = stubApi((c) =>
        c.url === `${API}/health` ? saude('desligada') : json([]),
      );
      renderizar(<App />);
      expect(await screen.findByRole('heading', { name: 'Monitoramentos' })).toBeInTheDocument();
      expect(screen.getByRole('button', { name: 'Trocar API' })).toBeInTheDocument();
      expect(screen.queryByRole('button', { name: 'Sair' })).not.toBeInTheDocument();
      await waitFor(() =>
        expect(chamadas.some((c) => c.url.startsWith(`${API}/monitoramentos?`))).toBe(true),
      );
      expect(chamadas.every((c) => c.cabecalhos.Authorization === undefined)).toBe(true);
    });

    it('"Trocar API" abre o gate, que deixa entrar sem token e guarda a URL nova', async () => {
      const outra = 'http://outra:9000';
      localStorage.setItem(CHAVE_TOKEN, 'guardado');
      stubApi((c) => (c.url.endsWith('/health') ? saude('desligada') : json([])));
      renderizar(<App />);
      fireEvent.click(await screen.findByRole('button', { name: 'Trocar API' }));
      fireEvent.change(await screen.findByLabelText(/URL da API/), { target: { value: outra } });
      expect(entrada('Token').value).toBe('');
      fireEvent.click(screen.getByRole('button', { name: 'Entrar' }));
      expect(await screen.findByRole('heading', { name: 'Monitoramentos' })).toBeInTheDocument();
      expect(localStorage.getItem(CHAVE_URL)).toBe(outra);
      // O token de antes fica: serve se a API voltar ao modo token.
      expect(localStorage.getItem(CHAVE_TOKEN)).toBe('guardado');
    });

    it('/health fora do ar com token salvo: age como no modo token e abre o painel', async () => {
      localStorage.setItem(CHAVE_TOKEN, 'salvo');
      const { chamadas } = stubApi((c) => {
        if (c.url === `${API}/health`) throw new TypeError('Failed to fetch');
        return json([]);
      });
      renderizar(<App />);
      expect(await screen.findByRole('heading', { name: 'Monitoramentos' })).toBeInTheDocument();
      expect(screen.getByRole('button', { name: 'Sair' })).toBeInTheDocument();
      await waitFor(() =>
        expect(chamadas.some((c) => c.url.startsWith(`${API}/monitoramentos?`))).toBe(true),
      );
      expect(
        chamadas
          .filter((c) => c.url.startsWith(API) && !c.url.endsWith('/health'))
          .every((c) => comToken(c, 'salvo')),
      ).toBe(true);
    });
  });

  describe('link das notificações: /?monitoramento={id} (D124)', () => {
    const MON = { id: 7, titulo: 'Casas no interior', estado: 'ativo' };
    const respostas = (c: Chamada) => {
      if (c.url === `${API}/monitoramentos/7`) return json(MON);
      if (c.url.startsWith(`${API}/monitoramentos/7/ofertas?`)) return json([]);
      if (c.url.startsWith(`${API}/monitoramentos/99`)) {
        return json({ detail: 'monitoramento não encontrado' }, 404);
      }
      return json([]);
    };

    it('abre as ofertas do monitoramento do link e tira o parâmetro da URL', async () => {
      window.history.replaceState(null, '', '/?monitoramento=7&outro=1');
      localStorage.setItem(CHAVE_TOKEN, 'salvo');
      const { chamadas } = stubApi(respostas);
      renderizar(<App />);
      expect(
        await screen.findByRole('heading', { level: 2, name: 'Casas no interior' }),
      ).toBeInTheDocument();
      await waitFor(() =>
        expect(chamadas.some((c) => c.url.startsWith(`${API}/monitoramentos/7/ofertas?`))).toBe(
          true,
        ),
      );
      expect(window.location.search).toBe('?outro=1');
      // "Voltar" leva à lista de monitoramentos, como nas ofertas abertas pela lista.
      fireEvent.click(screen.getByRole('button', { name: 'Voltar' }));
      expect(await screen.findByRole('heading', { name: 'Monitoramentos' })).toBeInTheDocument();
    });

    it('sem token, o link espera o TokenGate e abre depois de entrar', async () => {
      window.history.replaceState(null, '', '/?monitoramento=7');
      const { chamadas } = stubApi(respostas);
      renderizar(<App />);
      fireEvent.change(await screen.findByLabelText(/Token/), { target: { value: 'tok' } });
      expect(window.location.search).toBe('?monitoramento=7');
      fireEvent.click(screen.getByRole('button', { name: 'Entrar' }));
      expect(
        await screen.findByRole('heading', { level: 2, name: 'Casas no interior' }),
      ).toBeInTheDocument();
      expect(chamadas.some((c) => c.url === `${API}/monitoramentos/7`)).toBe(true);
      expect(window.location.search).toBe('');
    });

    it('monitoramento inexistente: avisa, fica na lista e tira o parâmetro', async () => {
      window.history.replaceState(null, '', '/?monitoramento=99');
      localStorage.setItem(CHAVE_TOKEN, 'salvo');
      stubApi(respostas);
      renderizar(<App />);
      expect(
        await screen.findByText(
          'Não foi possível abrir o monitoramento 99 do link: monitoramento não encontrado',
        ),
      ).toBeInTheDocument();
      expect(screen.getByRole('heading', { name: 'Monitoramentos' })).toBeInTheDocument();
      expect(window.location.search).toBe('');
    });
  });
});
