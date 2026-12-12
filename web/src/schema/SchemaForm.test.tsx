// SchemaForm desenhado a partir do schema real de `/verticais/imoveis/schema` (fixture).
import { useState } from 'react';
import { fireEvent, screen, within } from '@testing-library/react';

import type { LinhaMunicipio } from '../geo/proximidade';
import { renderizar } from '../test/render';
import { entrada } from '../test/campos';
import { SCHEMA_IMOVEIS } from '../test/schema';
import { paraParametros, valoresIniciais, type Valores } from './campos';
import { SchemaForm } from './SchemaForm';

const MUNICIPIOS: LinhaMunicipio[] = [
  ['São Paulo', 'SP', -23.5505, -46.6333],
  ['Campinas', 'SP', -22.9056, -47.0608],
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
      'Cidade',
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

  it('finalidade com "Compra" e "Aluguel"; tipos sem comercial nem outro', () => {
    montar();
    expect(screen.getByRole('radio', { name: 'Compra' })).toBeInTheDocument();
    expect(screen.getByRole('radio', { name: 'Aluguel' })).toBeInTheDocument();
    expect(screen.getByRole('checkbox', { name: 'Apartamento' })).toBeInTheDocument();
    expect(screen.getByRole('checkbox', { name: 'Casa' })).toBeInTheDocument();
    expect(screen.queryByRole('checkbox', { name: /comercial|outro/i })).not.toBeInTheDocument();
  });

  it('terreno só aparece com Compra e sai ao trocar para Aluguel (so_com)', () => {
    const saida = montar();
    expect(screen.queryByRole('checkbox', { name: 'Terreno' })).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole('radio', { name: 'Compra' }));
    fireEvent.click(screen.getByRole('checkbox', { name: 'Terreno' }));
    fireEvent.click(screen.getByRole('checkbox', { name: 'Casa' }));
    expect(saida.valores).toMatchObject({ finalidade: 'venda', tipos: ['casa', 'terreno'] });

    fireEvent.click(screen.getByRole('radio', { name: 'Aluguel' }));
    expect(screen.queryByRole('checkbox', { name: 'Terreno' })).not.toBeInTheDocument();
    expect(saida.valores).toMatchObject({ finalidade: 'aluguel', tipos: ['casa'] });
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

  it('widget de município: espera a UF e lista só as cidades dela', () => {
    const saida = montar();
    const cidade = entrada('Cidade');
    expect(cidade).toBeDisabled();
    expect(cidade).toHaveAttribute('placeholder', 'Escolha a UF primeiro');

    fireEvent.click(entrada('UF'));
    fireEvent.click(screen.getByRole('option', { name: 'SP' }));
    expect(saida.valores.uf).toBe('SP');

    const habilitada = entrada('Cidade');
    expect(habilitada).toBeEnabled();
    fireEvent.click(habilitada);
    const lista = screen.getByRole('listbox');
    const nomes = within(lista)
      .getAllByRole('option')
      .map((o) => o.textContent);
    expect(nomes).toEqual(['São Paulo', 'Campinas']);

    fireEvent.click(within(lista).getByRole('option', { name: 'Campinas' }));
    expect(saida.valores.cidade).toBe('Campinas');
    expect(paraParametros(SCHEMA_IMOVEIS, saida.valores)).toMatchObject({ uf: 'SP', cidade: 'Campinas' });
  });

  it('widget de município: digitar filtra e Enter escolhe a cidade filtrada (D117)', () => {
    const saida = montar({ uf: 'SP' });
    const cidade = entrada('Cidade');
    fireEvent.click(cidade);
    fireEvent.change(cidade, { target: { value: 'camp' } });
    expect(screen.getAllByRole('option').map((o) => o.textContent)).toEqual(['Campinas']);

    fireEvent.keyDown(cidade, { key: 'Enter', code: 'Enter' });
    expect(saida.valores.cidade).toBe('Campinas');
    expect(screen.queryByRole('listbox')).not.toBeInTheDocument();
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
