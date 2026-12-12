// Aba de busca avulsa (D118), com a API simulada (sem rede): envio de `{vertical, parametros}`,
// resultado com distância e desfecho por fonte, erros como mensagem e bloqueio durante a busca.
import { fireEvent, screen, waitFor, within } from '@testing-library/react';

import { criarCliente } from '../../api/client';
import { SessaoContexto } from '../../auth/sessao';
import { criarIndice, type LinhaMunicipio } from '../../geo/proximidade';
import { entrada } from '../../test/campos';
import { fetchFalso, json, type Chamada } from '../../test/fetchFalso';
import { renderizar } from '../../test/render';
import { SCHEMA_IMOVEIS } from '../../test/schema';
import { BuscaPage } from './BuscaPage';

const MUNICIPIOS: LinhaMunicipio[] = [
  ['São Paulo', 'SP', -23.5505, -46.6333],
  ['Campinas', 'SP', -22.9056, -47.0608],
  ['Belo Horizonte', 'MG', -19.9167, -43.9345],
];

vi.mock('../../geo/useMunicipios', () => ({
  useMunicipios: () => ({ municipios: MUNICIPIOS, indice: criarIndice(MUNICIPIOS) }),
}));

const SAIDA = {
  vertical: 'imoveis',
  fontes: [{ fonte: 'olx', outcome: 'ok', stop_reason: 'ultima_pagina', itens: 1 }],
  itens: [
    {
      fonte: 'olx',
      codigo_na_fonte: '123',
      link: 'https://exemplo.invalid/123',
      titulo: 'Apartamento 2 quartos',
      finalidade: 'aluguel',
      preco_aluguel_cent: 300000,
      total_mensal_cent: 350000,
      uf: 'SP',
      cidade: 'São Paulo',
      bairro: 'Centro',
      atributos: { condominio_cent: 40000, iptu_cent: 10000, quartos: 2, area_m2: 60 },
    },
  ],
};

function api(responder: (c: Chamada) => Response | Promise<Response> = () => json(SAIDA)) {
  return fetchFalso((c) => {
    if (c.metodo === 'GET' && c.url === '/verticais')
      return json([{ slug: 'imoveis', nome: 'Imóveis', fontes: [] }]);
    if (c.metodo === 'GET' && c.url === '/verticais/imoveis/schema') return json(SCHEMA_IMOVEIS);
    if (c.metodo === 'POST' && c.url === '/busca') return responder(c);
    return json({ detail: `rota inesperada ${c.metodo} ${c.url}` }, 404);
  });
}

function montar(f: typeof fetch) {
  const cliente = criarCliente({ baseUrl: '', token: 't', fetch: f });
  renderizar(
    <SessaoContexto.Provider value={{ cliente, sair: () => {} }}>
      <BuscaPage />
    </SessaoContexto.Provider>,
  );
}

function escolher(rotulo: string, opcao: string) {
  fireEvent.click(entrada(rotulo));
  fireEvent.click(screen.getByRole('option', { name: opcao }));
}

async function preencherEBuscar(referencia = true) {
  fireEvent.click(await screen.findByRole('radio', { name: 'Aluguel' }));
  escolher('UF', 'SP');
  escolher('Cidade', 'São Paulo');
  fireEvent.change(entrada('Preço máximo'), { target: { value: 'R$ 3.500,00' } });
  if (referencia) escolher('Cidade de referência', 'Campinas - SP');
  fireEvent.click(screen.getByRole('button', { name: 'Buscar' }));
}

const posts = (chamadas: Chamada[]) =>
  chamadas.filter((c) => c.metodo === 'POST' && c.url === '/busca');

describe('BuscaPage', () => {
  it('envia {vertical, parametros} com o preço em centavos e mostra o resultado', async () => {
    const { fetch, chamadas } = api();
    montar(fetch);
    await preencherEBuscar();

    expect(await screen.findByText('Apartamento 2 quartos')).toBeInTheDocument();
    expect(posts(chamadas)[0]?.corpo).toEqual({
      vertical: 'imoveis',
      parametros: {
        finalidade: 'aluguel',
        uf: 'SP',
        cidade: 'São Paulo',
        preco_max_cent: 350000,
      },
    });
    // distância até a cidade de referência
    expect(screen.getByLabelText(/^Distância: /)).toBeInTheDocument();
    expect(screen.getByText(/Distância até Campinas - SP/)).toBeInTheDocument();
    // desfecho por fonte
    const tabela = screen.getByRole('table', { name: 'Desfecho por fonte' });
    expect(within(tabela).getByText('olx')).toBeInTheDocument();
    expect(within(tabela).getByText('ok')).toBeInTheDocument();
    expect(within(tabela).getByText('ultima_pagina')).toBeInTheDocument();
    // sem favorito nem exclusão (D118 item 2)
    expect(screen.queryByRole('button', { name: /favorito/i })).toBeNull();
    expect(screen.queryByRole('button', { name: 'Excluir' })).toBeNull();
  });

  it('sem cidade de referência, a oferta fica sem distância', async () => {
    const { fetch } = api();
    montar(fetch);
    await preencherEBuscar(false);
    expect(await screen.findByText('Apartamento 2 quartos')).toBeInTheDocument();
    expect(screen.queryByLabelText(/^Distância: /)).toBeNull();
    expect(screen.getByText(/Sem cidade de referência/)).toBeInTheDocument();
  });

  it.each([
    [503, 'agendador desligado', /precisa do agendador ligado/],
    [422, 'parâmetros inválidos', /parâmetros inválidos/],
    [409, 'sem fonte ativa', /sem fonte ativa/],
  ])('o %i vira mensagem', async (status, detail, esperado) => {
    const { fetch } = api(() => json({ detail }, status));
    montar(fetch);
    await preencherEBuscar();
    expect(await screen.findByText(esperado)).toBeInTheDocument();
  });

  it('desabilita o botão enquanto busca e não envia duas vezes', async () => {
    let liberar: (r: Response) => void = () => {};
    const { fetch, chamadas } = api(
      () =>
        new Promise<Response>((ok) => {
          liberar = ok;
        }),
    );
    montar(fetch);
    await preencherEBuscar();

    const botao = await screen.findByRole('button', { name: /Buscar/ });
    await waitFor(() => expect(botao).toBeDisabled());
    expect(screen.getByText(/Buscando nas fontes/)).toBeInTheDocument();
    fireEvent.submit(botao.closest('form') as HTMLFormElement);
    expect(posts(chamadas)).toHaveLength(1);

    liberar(json(SAIDA));
    expect(await screen.findByText('Apartamento 2 quartos')).toBeInTheDocument();
    expect(botao).not.toBeDisabled();
  });
});
