// Fluxo do TokenGate (D115 itens 3 e 4): sem token, o gate; com token aceito, o painel; um 401
// em qualquer chamada apaga o token e volta ao gate. fetch simulado, sem rede.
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

afterEach(() => {
  vi.unstubAllGlobals();
  localStorage.clear();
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
});
