// SchemaForm desenhado a partir do schema real de `/verticais/imoveis/schema` (fixture).
import { useState } from 'react';
import { fireEvent, screen, within } from '@testing-library/react';

import type { LinhaMunicipio } from '../geo/useMunicipios';
import { renderizar } from '../test/render';
import { entrada } from '../test/campos';
import { SCHEMA_IMOVEIS } from '../test/schema';
import { paraParametros, valoresIniciais, type Valores } from './campos';
import { SchemaForm } from './SchemaForm';

const MUNICIPIOS: LinhaMunicipio[] = [
  ['São Paulo', 'SP', -23.5505, -46.6333],
  ['Campinas', 'SP', -22.9056, -47.0608],
  ['Santos', 'SP', -23.9608, -46.3336],
  ['Belo Horizonte', 'MG', -19.9167, -43.9345],
];

/** Guarda os valores como o MonitoramentoForm faz e expõe o último para o teste. */
function montar(iniciais: Valores = {}) {
  const saida: { valores: Valores } = { valores: {} };
  function Envoltorio() {
    const [valores, setValores] = useState<Valores>({
      ...valoresIniciais(SCHEMA_IMOVEIS),
      ...iniciais,
    });
    saida.valores = valores;
    return (
      <SchemaForm
        schema={SCHEMA_IMOVEIS}
        valores={valores}
        onChange={setValores}
        municipios={MUNICIPIOS}
      />
    );
  }
  renderizar(<Envoltorio />);
  return saida;
}

describe('SchemaForm com o schema de imóveis', () => {
  it('desenha um campo por propriedade, com os títulos do schema', () => {
    montar();
    for (const rotulo of [
      'UF',
      'Cidades',
      'Bairros',
      'Preço mínimo',
      'Preço máximo',
      'Quartos (mínimo)',
      'Área mínima (m²)',
      'Vagas (mínimo)',
    ]) {
      expect(entrada(rotulo)).toBeInTheDocument();
    }
    expect(screen.getByRole('radiogroup', { name: /Finalidade/ })).toBeInTheDocument();
    expect(screen.getByRole('group', { name: /Tipos de imóvel/ })).toBeInTheDocument();
  });

  it('a finalidade vem primeiro no formulário (D119 item 4)', () => {
    const { container } = renderizar(
      <SchemaForm
        schema={SCHEMA_IMOVEIS}
        valores={valoresIniciais(SCHEMA_IMOVEIS)}
        onChange={() => {}}
        municipios={MUNICIPIOS}
      />,
    );
    const grade = container.querySelector('.mantine-SimpleGrid-root');
    const primeiro = grade?.firstElementChild as HTMLElement | null;
    expect(primeiro).toContainElement(screen.getByRole('radiogroup', { name: /Finalidade/ }));
  });

  it('finalidade com "Compra" e "Aluguel"; tipos sem comercial nem outro', () => {
    montar();
    expect(screen.getByRole('radio', { name: 'Compra' })).toBeInTheDocument();
    expect(screen.getByRole('radio', { name: 'Aluguel' })).toBeInTheDocument();
    expect(screen.getByRole('checkbox', { name: 'Apartamento' })).toBeInTheDocument();
    expect(screen.getByRole('checkbox', { name: 'Casa' })).toBeInTheDocument();
    expect(screen.queryByRole('checkbox', { name: /comercial|outro/i })).not.toBeInTheDocument();
  });

  it('"Terreno" aparece sempre, mesmo sem finalidade e com Aluguel (D119 item 4)', () => {
    montar();
    expect(screen.getByRole('checkbox', { name: 'Terreno' })).toBeInTheDocument();
    fireEvent.click(screen.getByRole('radio', { name: 'Aluguel' }));
    expect(screen.getByRole('checkbox', { name: 'Terreno' })).toBeInTheDocument();
  });

  it('marcar "Terreno" escolhe "Compra"; trocar para Aluguel tira o terreno (D92, D119)', () => {
    const saida = montar();
    fireEvent.click(screen.getByRole('radio', { name: 'Aluguel' }));
    fireEvent.click(screen.getByRole('checkbox', { name: 'Casa' }));
    fireEvent.click(screen.getByRole('checkbox', { name: 'Terreno' }));
    expect(saida.valores).toMatchObject({ finalidade: 'venda', tipos: ['casa', 'terreno'] });
    expect(screen.getByRole('radio', { name: 'Compra' })).toBeChecked();

    fireEvent.click(screen.getByRole('radio', { name: 'Aluguel' }));
    expect(saida.valores).toMatchObject({ finalidade: 'aluguel', tipos: ['casa'] });
    expect(screen.getByRole('checkbox', { name: 'Terreno' })).not.toBeChecked();
  });

  it('marcar "Terreno" sem finalidade também escolhe "Compra"', () => {
    const saida = montar();
    fireEvent.click(screen.getByRole('checkbox', { name: 'Terreno' }));
    expect(saida.valores).toMatchObject({ finalidade: 'venda', tipos: ['terreno'] });
  });

  it('UF pela sigla, numa lista com as 27', () => {
    montar();
    fireEvent.click(entrada('UF'));
    const opcoes = screen.getAllByRole('option').map((o) => o.textContent);
    expect(opcoes).toHaveLength(27);
    expect(opcoes).toContain('SP');
  });

  it('UF: digitar filtra e Enter escolhe a opção filtrada (D117)', () => {
    const saida = montar();
    const uf = entrada('UF');
    fireEvent.click(uf);
    fireEvent.change(uf, { target: { value: 'sp' } });
    expect(screen.getAllByRole('option').map((o) => o.textContent)).toEqual(['SP']);

    fireEvent.keyDown(uf, { key: 'Enter', code: 'Enter' });
    expect(saida.valores.uf).toBe('SP');
    expect(uf).toHaveValue('SP');
    expect(screen.queryByRole('listbox')).not.toBeInTheDocument();
  });

  it('cidades: espera a UF, lista só as cidades dela e aceita várias (D119 item 3)', () => {
    const saida = montar();
    const cidades = entrada('Cidades');
    expect(cidades).toBeDisabled();
    expect(cidades).toHaveAttribute('placeholder', 'Escolha a UF primeiro');

    fireEvent.click(entrada('UF'));
    fireEvent.click(screen.getByRole('option', { name: 'SP' }));
    expect(saida.valores.uf).toBe('SP');

    const habilitada = entrada('Cidades');
    expect(habilitada).toBeEnabled();
    fireEvent.click(habilitada);
    const lista = screen.getByRole('listbox');
    const nomes = within(lista)
      .getAllByRole('option')
      .map((o) => o.textContent);
    expect(nomes).toEqual(['São Paulo', 'Campinas', 'Santos']);

    fireEvent.click(within(lista).getByRole('option', { name: 'Campinas' }));
    fireEvent.click(screen.getByRole('option', { name: 'Santos' }));
    expect(saida.valores.cidades).toEqual(['Campinas', 'Santos']);
    expect(paraParametros(SCHEMA_IMOVEIS, saida.valores)).toMatchObject({
      uf: 'SP',
      cidades: ['Campinas', 'Santos'],
    });
  });

  it('cidades: trocar a UF limpa as cidades escolhidas', () => {
    const saida = montar({ uf: 'SP', cidades: ['Campinas', 'Santos'] });
    fireEvent.click(entrada('UF'));
    fireEvent.click(screen.getByRole('option', { name: 'MG' }));
    expect(saida.valores).toMatchObject({ uf: 'MG', cidades: [] });
    fireEvent.click(entrada('Cidades'));
    expect(screen.getAllByRole('option').map((o) => o.textContent)).toEqual(['Belo Horizonte']);
  });

  it('cidades: digitar filtra e Enter escolhe a cidade filtrada (D117)', () => {
    const saida = montar({ uf: 'SP' });
    const cidades = entrada('Cidades');
    fireEvent.click(cidades);
    fireEvent.change(cidades, { target: { value: 'camp' } });
    expect(screen.getAllByRole('option').map((o) => o.textContent)).toEqual(['Campinas']);

    fireEvent.keyDown(cidades, { key: 'Enter', code: 'Enter' });
    expect(saida.valores.cidades).toEqual(['Campinas']);
  });

  it('dinheiro: a tela recebe reais e a API recebe centavos', () => {
    const saida = montar({ finalidade: 'aluguel', uf: 'SP' });
    const campo = entrada('Preço máximo');
    fireEvent.change(campo, { target: { value: 'R$ 4.500,50' } });
    // O NumberInput do Mantine devolve texto quando há zero no fim das casas decimais.
    expect(Number(saida.valores.preco_max_cent)).toBe(4500.5);
    expect(paraParametros(SCHEMA_IMOVEIS, saida.valores)).toEqual({
      finalidade: 'aluguel',
      uf: 'SP',
      preco_max_cent: 450050,
    });
  });

  it('mostra os erros recebidos', () => {
    renderizar(
      <SchemaForm
        schema={SCHEMA_IMOVEIS}
        valores={valoresIniciais(SCHEMA_IMOVEIS)}
        onChange={() => {}}
        municipios={MUNICIPIOS}
        erros={{ uf: 'Obrigatório' }}
      />,
    );
    expect(screen.getByText('Obrigatório')).toBeInTheDocument();
  });
});
