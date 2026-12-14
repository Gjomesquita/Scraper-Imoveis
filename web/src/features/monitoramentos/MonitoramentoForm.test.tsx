// Criação de monitoramento de aluguel e de compra pelo formulário gerado do schema (`05`,
// critério da fatia 9), com a API simulada (sem rede).
import { fireEvent, screen, waitFor, within } from '@testing-library/react';

import { criarCliente } from '../../api/client';
import { SessaoContexto } from '../../auth/sessao';
import { fetchFalso, json, type Chamada } from '../../test/fetchFalso';
import { renderizar } from '../../test/render';
import { entrada } from '../../test/campos';
import { SCHEMA_IMOVEIS } from '../../test/schema';
import { MonitoramentoForm } from './MonitoramentoForm';

vi.mock('../../geo/useMunicipios', () => ({
  useMunicipios: () => ({
    municipios: [
      ['São Paulo', 'SP', -23.5505, -46.6333],
      ['Campinas', 'SP', -22.9056, -47.0608],
      ['Belo Horizonte', 'MG', -19.9167, -43.9345],
      ['Extrema', 'MG', -22.854, -46.3178],
    ],
  }),
}));

function api(criar: (c: Chamada) => Response = (c) => json({ id: 1, ...(c.corpo as object) }, 201)) {
  return fetchFalso((c) => {
    if (c.metodo === 'GET' && c.url === '/verticais')
      return json([{ slug: 'imoveis', nome: 'Imóveis', fontes: [] }]);
    if (c.metodo === 'GET' && c.url === '/verticais/imoveis/schema') return json(SCHEMA_IMOVEIS);
    if (c.metodo === 'POST' && c.url === '/monitoramentos') return criar(c);
    return json({ detail: `rota inesperada ${c.metodo} ${c.url}` }, 404);
  });
}

function montar(f: typeof fetch) {
  const aoSalvar = vi.fn();
  const cliente = criarCliente({ baseUrl: '', token: 't', fetch: f });
  renderizar(
    <SessaoContexto.Provider value={{ cliente, autenticacao: 'token', sair: () => {} }}>
      <MonitoramentoForm aoSalvar={aoSalvar} aoCancelar={() => {}} />
    </SessaoContexto.Provider>,
  );
  return aoSalvar;
}

/** Abre o campo e clica na opção dada, dentro da lista dele (`aria-controls`). */
function escolher(rotulo: string, opcao: string) {
  const campo = entrada(rotulo);
  fireEvent.click(campo);
  const id = campo.getAttribute('aria-controls');
  const lista = id ? document.getElementById(id) : null;
  if (!lista) throw new Error(`a lista de "${rotulo}" não abriu`);
  fireEvent.click(within(lista).getByRole('option', { name: opcao }));
  fireEvent.blur(campo);
}

const corpoDoPost = (chamadas: Chamada[]) =>
  chamadas.find((c) => c.metodo === 'POST' && c.url === '/monitoramentos')?.corpo;

describe('MonitoramentoForm', () => {
  it('cria um monitoramento de aluguel com cidades de duas UFs (D120)', async () => {
    const { fetch, chamadas } = api();
    const aoSalvar = montar(fetch);

    fireEvent.click(await screen.findByRole('radio', { name: 'Aluguel' }));
    fireEvent.change(entrada('Título'), { target: { value: '  Ape perto do trabalho ' } });
    escolher('UF', 'SP');
    escolher('Cidades', 'São Paulo');
    escolher('Cidades', 'Campinas');
    escolher('UF', 'MG');
    escolher('Cidades', 'Extrema');
    fireEvent.click(screen.getByRole('checkbox', { name: 'Apartamento' }));
    fireEvent.change(entrada('Preço máximo'), { target: { value: 'R$ 3.500,00' } });
    fireEvent.change(entrada('Quartos (mínimo)'), { target: { value: '2' } });
    escolher('Frequência', 'A cada 3 horas');
    fireEvent.click(screen.getByRole('button', { name: 'Criar monitoramento' }));

    await waitFor(() => expect(aoSalvar).toHaveBeenCalled());
    expect(corpoDoPost(chamadas)).toEqual({
      vertical: 'imoveis',
      titulo: 'Ape perto do trabalho',
      frequencia_min: 180,
      hora_diario_min: null,
      notificar: true,
      parametros: {
        finalidade: 'aluguel',
        tipos: ['apartamento'],
        cidades: [
          { uf: 'SP', nome: 'São Paulo' },
          { uf: 'SP', nome: 'Campinas' },
          { uf: 'MG', nome: 'Extrema' },
        ],
        preco_max_cent: 350000,
        quartos_min: 2,
      },
    });
  });

  it('cria um monitoramento de compra de terreno, diário na hora local', async () => {
    const { fetch, chamadas } = api();
    const aoSalvar = montar(fetch);

    // D119 item 4: "Terreno" aparece com Aluguel, e marcá-lo escolhe "Compra".
    fireEvent.click(await screen.findByRole('radio', { name: 'Aluguel' }));
    fireEvent.change(entrada('Título'), { target: { value: 'Terreno em BH' } });
    escolher('UF', 'MG');
    escolher('Cidades', 'Belo Horizonte');
    fireEvent.click(screen.getByRole('checkbox', { name: 'Terreno' }));
    expect(screen.getByRole('radio', { name: 'Compra' })).toBeChecked();
    fireEvent.change(entrada('Preço mínimo'), { target: { value: 'R$ 150.000,00' } });
    escolher('Frequência', 'Diária');
    fireEvent.change(entrada('Hora (horário local)'), { target: { value: '09:30' } });
    fireEvent.click(screen.getByRole('switch', { name: 'Notificar novidades' }));
    fireEvent.click(screen.getByRole('button', { name: 'Criar monitoramento' }));

    await waitFor(() => expect(aoSalvar).toHaveBeenCalled());
    // 09:30 local gravado em UTC (D108 item 1), no fuso de quem roda o teste
    const utc = (((9 * 60 + 30 + new Date().getTimezoneOffset()) % 1440) + 1440) % 1440;
    expect(corpoDoPost(chamadas)).toMatchObject({
      titulo: 'Terreno em BH',
      frequencia_min: 1440,
      hora_diario_min: utc,
      notificar: false,
      parametros: {
        finalidade: 'venda',
        cidades: [{ uf: 'MG', nome: 'Belo Horizonte' }],
        tipos: ['terreno'],
        preco_min_cent: 15000000,
      },
    });
    expect(corpoDoPost(chamadas)).not.toHaveProperty('referencia_cidade');
    expect(corpoDoPost(chamadas)).not.toHaveProperty('referencia_uf');
  });

  it('sem cidade de referência nem distância no formulário (D119 item 1)', async () => {
    const { fetch } = api();
    montar(fetch);
    await screen.findByRole('radio', { name: 'Aluguel' });
    expect(screen.queryByText(/refer[êe]ncia|dist[âa]ncia/i)).not.toBeInTheDocument();
  });

  it('sem os obrigatórios não chama a API', async () => {
    const { fetch, chamadas } = api();
    montar(fetch);
    await screen.findByRole('radio', { name: 'Aluguel' });
    fireEvent.click(screen.getByRole('button', { name: 'Criar monitoramento' }));
    expect(await screen.findByText('Informe um título')).toBeInTheDocument();
    expect(screen.getAllByText('Obrigatório')).toHaveLength(2);
    expect(corpoDoPost(chamadas)).toBeUndefined();
  });

  it('sem cidade acusa erro e não chama a API; o aviso some ao escolher uma (D117, D120)', async () => {
    const { fetch, chamadas } = api();
    montar(fetch);
    fireEvent.click(await screen.findByRole('radio', { name: 'Aluguel' }));
    fireEvent.change(entrada('Título'), { target: { value: 'Ape' } });
    fireEvent.click(screen.getByRole('button', { name: 'Criar monitoramento' }));
    expect(await screen.findAllByText('Obrigatório')).toHaveLength(1);
    expect(entrada('Cidades')).toHaveAttribute('aria-invalid', 'true');
    expect(corpoDoPost(chamadas)).toBeUndefined();

    escolher('UF', 'SP');
    // Escolher a UF auxiliar não resolve: o que falta é a cidade.
    expect(screen.getAllByText('Obrigatório')).toHaveLength(1);
    escolher('Cidades', 'Campinas');
    expect(screen.queryByText('Obrigatório')).not.toBeInTheDocument();
    expect(entrada('Cidades')).not.toHaveAttribute('aria-invalid', 'true');
  });

  it('Enter na UF e na cidade escolhe a opção filtrada e o envio leva a cidade (D117)', async () => {
    const { fetch, chamadas } = api();
    const aoSalvar = montar(fetch);
    fireEvent.click(await screen.findByRole('radio', { name: 'Aluguel' }));
    fireEvent.change(entrada('Título'), { target: { value: 'Ape' } });

    const uf = entrada('UF');
    fireEvent.click(uf);
    fireEvent.change(uf, { target: { value: 'SP' } });
    fireEvent.keyDown(uf, { key: 'Enter', code: 'Enter' });
    expect(uf).toHaveValue('SP');

    const cidades = entrada('Cidades');
    expect(cidades).toBeEnabled();
    fireEvent.click(cidades);
    fireEvent.change(cidades, { target: { value: 'camp' } });
    fireEvent.keyDown(cidades, { key: 'Enter', code: 'Enter' });
    expect(corpoDoPost(chamadas)).toBeUndefined();

    fireEvent.click(screen.getByRole('button', { name: 'Criar monitoramento' }));
    await waitFor(() => expect(aoSalvar).toHaveBeenCalled());
    expect(corpoDoPost(chamadas)).toMatchObject({
      parametros: { finalidade: 'aluguel', cidades: [{ uf: 'SP', nome: 'Campinas' }] },
    });
    expect(corpoDoPost(chamadas)).not.toHaveProperty('parametros.uf');
  });

  it('cidade removida pela lista não vai no envio (D121 item 7)', async () => {
    const { fetch, chamadas } = api();
    const aoSalvar = montar(fetch);
    fireEvent.click(await screen.findByRole('radio', { name: 'Compra' }));
    fireEvent.change(entrada('Título'), { target: { value: 'Casas' } });
    escolher('UF', 'SP');
    escolher('Cidades', 'Campinas');
    escolher('UF', 'MG');
    escolher('Cidades', 'Extrema');

    const lista = screen.getByRole('list', { name: 'Cidades escolhidas' });
    fireEvent.click(within(lista).getByRole('button', { name: 'Remover Campinas/SP' }));
    expect(within(lista).getAllByRole('listitem').map((li) => li.textContent)).toEqual([
      'Extrema/MG',
    ]);

    fireEvent.click(screen.getByRole('button', { name: 'Criar monitoramento' }));
    await waitFor(() => expect(aoSalvar).toHaveBeenCalled());
    expect(corpoDoPost(chamadas)).toMatchObject({
      parametros: { finalidade: 'venda', cidades: [{ uf: 'MG', nome: 'Extrema' }] },
    });
  });

  it('mostra o detail do 422 do servidor', async () => {
    const { fetch } = api(() =>
      json({ detail: [{ loc: ['body', 'titulo'], msg: 'muito longo', type: 'x' }] }, 422),
    );
    const aoSalvar = montar(fetch);
    fireEvent.click(await screen.findByRole('radio', { name: 'Aluguel' }));
    fireEvent.change(entrada('Título'), { target: { value: 'X' } });
    escolher('UF', 'SP');
    escolher('Cidades', 'Campinas');
    fireEvent.click(screen.getByRole('button', { name: 'Criar monitoramento' }));
    expect(await screen.findByText('titulo: muito longo')).toBeInTheDocument();
    expect(aoSalvar).not.toHaveBeenCalled();
  });

  it('mostra a recusa (422) de busca que não cabe no orçamento da fonte (D120 item 5)', async () => {
    const recusa = 'As buscas pedidas passam do limite da fonte; divida em mais de um monitoramento.';
    const { fetch } = api(() => json({ detail: recusa }, 422));
    const aoSalvar = montar(fetch);
    fireEvent.click(await screen.findByRole('radio', { name: 'Compra' }));
    fireEvent.change(entrada('Título'), { target: { value: 'Duas UFs' } });
    for (const [uf, cidade] of [
      ['SP', 'Campinas'],
      ['MG', 'Extrema'],
    ] as const) {
      escolher('UF', uf);
      escolher('Cidades', cidade);
    }
    fireEvent.click(screen.getByRole('button', { name: 'Criar monitoramento' }));
    expect(await screen.findByText(recusa)).toBeInTheDocument();
    expect(aoSalvar).not.toHaveBeenCalled();
  });
});
