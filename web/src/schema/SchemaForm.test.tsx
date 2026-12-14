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
  ['Extrema', 'MG', -22.854, -46.3178],
  ['Bom Jesus', 'PI', -9.0744, -44.3586],
  ['Bom Jesus', 'RS', -28.6697, -50.4295],
];

/** Textos das opções abertas pelo campo (a lista que ele controla, `aria-controls`). */
function opcoesDe(campo: HTMLElement): (string | null)[] {
  const id = campo.getAttribute('aria-controls');
  const lista = id ? document.getElementById(id) : null;
  if (!lista) return [];
  return within(lista)
    .queryAllByRole('option')
    .map((o) => o.textContent);
}

/** Abre o campo e clica na opção dada, dentro da lista dele. */
function escolher(rotulo: string, opcao: string) {
  const campo = entrada(rotulo);
  fireEvent.click(campo);
  const id = campo.getAttribute('aria-controls');
  const lista = id ? document.getElementById(id) : null;
  if (!lista) throw new Error(`a lista de "${rotulo}" não abriu`);
  fireEvent.click(within(lista).getByRole('option', { name: opcao }));
  fireEvent.blur(campo);
}

/** Textos das linhas da lista de cidades escolhidas (D121 item 7); vazio se não há lista. */
function escolhidas(): (string | null)[] {
  const lista = screen.queryByRole('list', { name: 'Cidades escolhidas' });
  if (!lista) return [];
  return within(lista)
    .getAllByRole('listitem')
    .map((li) => li.textContent);
}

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

  it('UF auxiliar das cidades pela sigla, numa lista com as 27 (D120 item 6)', () => {
    montar();
    const uf = entrada('UF');
    fireEvent.click(uf);
    const opcoes = opcoesDe(uf);
    expect(opcoes).toHaveLength(27);
    expect(opcoes).toContain('SP');
  });

  it('UF auxiliar: digitar filtra e Enter escolhe a opção filtrada, sem ir nos parâmetros (D117)', () => {
    const saida = montar();
    const uf = entrada('UF');
    fireEvent.click(uf);
    fireEvent.change(uf, { target: { value: 'sp' } });
    expect(opcoesDe(uf)).toEqual(['SP']);

    fireEvent.keyDown(uf, { key: 'Enter', code: 'Enter' });
    expect(uf).toHaveValue('SP');
    expect(screen.queryByRole('listbox')).not.toBeInTheDocument();
    expect(entrada('Cidades')).toBeEnabled();
    expect(saida.valores).not.toHaveProperty('uf');
    expect(paraParametros(SCHEMA_IMOVEIS, saida.valores)).not.toHaveProperty('uf');
  });

  it('cidades: espera a UF e lista só as cidades dela', () => {
    montar();
    const cidades = entrada('Cidades');
    expect(cidades).toBeDisabled();
    expect(cidades).toHaveAttribute('placeholder', 'Escolha a UF primeiro');

    escolher('UF', 'SP');
    const habilitada = entrada('Cidades');
    expect(habilitada).toBeEnabled();
    fireEvent.click(habilitada);
    expect(opcoesDe(habilitada)).toEqual(['São Paulo', 'Campinas', 'Santos']);
  });

  it('cidades de duas UFs: trocar a UF auxiliar não apaga as escolhidas, que aparecem com a UF', () => {
    const saida = montar({ finalidade: 'venda' });
    escolher('UF', 'SP');
    escolher('Cidades', 'Campinas');
    expect(saida.valores.cidades).toEqual([{ uf: 'SP', nome: 'Campinas' }]);

    escolher('UF', 'MG');
    expect(saida.valores.cidades).toEqual([{ uf: 'SP', nome: 'Campinas' }]);
    const cidades = entrada('Cidades');
    fireEvent.click(cidades);
    expect(opcoesDe(cidades)).toEqual(['Belo Horizonte', 'Extrema']);
    escolher('Cidades', 'Extrema');

    expect(saida.valores.cidades).toEqual([
      { uf: 'SP', nome: 'Campinas' },
      { uf: 'MG', nome: 'Extrema' },
    ]);
    expect(escolhidas()).toEqual(['Campinas/SP', 'Extrema/MG']);
    expect(paraParametros(SCHEMA_IMOVEIS, saida.valores)).toEqual({
      finalidade: 'venda',
      cidades: [
        { uf: 'SP', nome: 'Campinas' },
        { uf: 'MG', nome: 'Extrema' },
      ],
    });
  });

  it('cidades: o município escolhido sai das opções e não se repete', () => {
    const saida = montar();
    escolher('UF', 'SP');
    escolher('Cidades', 'Campinas');
    const cidades = entrada('Cidades');
    fireEvent.click(cidades);
    expect(opcoesDe(cidades)).toEqual(['São Paulo', 'Santos']);
    fireEvent.blur(cidades);

    // Voltar à UF depois de passar por outra também não traz a escolhida de volta.
    escolher('UF', 'MG');
    escolher('UF', 'SP');
    fireEvent.click(entrada('Cidades'));
    expect(opcoesDe(entrada('Cidades'))).toEqual(['São Paulo', 'Santos']);
    expect(saida.valores.cidades).toEqual([{ uf: 'SP', nome: 'Campinas' }]);
  });

  it('cidades: o mesmo nome em UFs diferentes são municípios diferentes', () => {
    const saida = montar();
    escolher('UF', 'PI');
    escolher('Cidades', 'Bom Jesus');
    escolher('UF', 'RS');
    escolher('Cidades', 'Bom Jesus');
    expect(saida.valores.cidades).toEqual([
      { uf: 'PI', nome: 'Bom Jesus' },
      { uf: 'RS', nome: 'Bom Jesus' },
    ]);
    expect(escolhidas()).toEqual(['Bom Jesus/PI', 'Bom Jesus/RS']);
  });

  it('cidades: digitar filtra e Enter escolhe a primeira cidade filtrada (D117)', () => {
    const saida = montar();
    escolher('UF', 'SP');
    const cidades = entrada('Cidades');
    fireEvent.click(cidades);
    fireEvent.change(cidades, { target: { value: 'camp' } });
    expect(opcoesDe(cidades)).toEqual(['Campinas']);

    fireEvent.keyDown(cidades, { key: 'Enter', code: 'Enter' });
    expect(saida.valores.cidades).toEqual([{ uf: 'SP', nome: 'Campinas' }]);
    expect(escolhidas()).toEqual(['Campinas/SP']);
    // A busca é limpa e o campo fica pronto para a próxima.
    expect(entrada('Cidades')).toHaveValue('');

    fireEvent.change(entrada('Cidades'), { target: { value: 'san' } });
    fireEvent.keyDown(entrada('Cidades'), { key: 'Enter', code: 'Enter' });
    expect(escolhidas()).toEqual(['Campinas/SP', 'Santos/SP']);
  });

  it('cidades escolhidas ficam numa lista abaixo do campo, uma por linha com a UF (D121 item 7)', () => {
    montar();
    expect(screen.queryByRole('list', { name: 'Cidades escolhidas' })).not.toBeInTheDocument();

    escolher('UF', 'SP');
    escolher('Cidades', 'São Paulo');
    escolher('UF', 'MG');
    escolher('Cidades', 'Extrema');

    const lista = screen.getByRole('list', { name: 'Cidades escolhidas' });
    expect(escolhidas()).toEqual(['São Paulo/SP', 'Extrema/MG']);
    // Abaixo do campo, e nada dentro dele: o input só guarda a busca.
    const campo = entrada('Cidades');
    expect(campo.compareDocumentPosition(lista) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(campo).toHaveValue('');
    expect(campo.parentElement).not.toHaveTextContent('São Paulo/SP');
    // Cada linha tem o seu botão de remover, rotulado com a cidade.
    for (const item of within(lista).getAllByRole('listitem')) {
      const rotulo = item.textContent ?? '';
      expect(within(item).getByRole('button', { name: `Remover ${rotulo}` })).toBeInTheDocument();
    }
  });

  it('cidades: remover pela lista tira só aquela e ela volta às opções (D121 item 7)', () => {
    const saida = montar();
    escolher('UF', 'SP');
    escolher('Cidades', 'Campinas');
    escolher('Cidades', 'Santos');
    escolher('UF', 'MG');
    escolher('Cidades', 'Extrema');

    fireEvent.click(screen.getByRole('button', { name: 'Remover Campinas/SP' }));
    expect(saida.valores.cidades).toEqual([
      { uf: 'SP', nome: 'Santos' },
      { uf: 'MG', nome: 'Extrema' },
    ]);
    expect(escolhidas()).toEqual(['Santos/SP', 'Extrema/MG']);
    // Remover não mexe na UF auxiliar.
    expect(entrada('UF')).toHaveValue('MG');

    escolher('UF', 'SP');
    fireEvent.click(entrada('Cidades'));
    expect(opcoesDe(entrada('Cidades'))).toEqual(['São Paulo', 'Campinas']);
    fireEvent.blur(entrada('Cidades'));

    fireEvent.click(screen.getByRole('button', { name: 'Remover Santos/SP' }));
    fireEvent.click(screen.getByRole('button', { name: 'Remover Extrema/MG' }));
    expect(saida.valores.cidades).toEqual([]);
    expect(screen.queryByRole('list', { name: 'Cidades escolhidas' })).not.toBeInTheDocument();
  });

  it('cidades salvas aparecem com a UF e a UF auxiliar começa na da primeira', () => {
    montar({
      cidades: [
        { uf: 'MG', nome: 'Extrema' },
        { uf: 'SP', nome: 'Campinas' },
      ],
    });
    expect(escolhidas()).toEqual(['Extrema/MG', 'Campinas/SP']);
    expect(entrada('UF')).toHaveValue('MG');
  });

  it('dinheiro: a tela recebe reais e a API recebe centavos', () => {
    const cidades = [{ uf: 'SP', nome: 'Santos' }];
    const saida = montar({ finalidade: 'aluguel', cidades });
    const campo = entrada('Preço máximo');
    fireEvent.change(campo, { target: { value: 'R$ 4.500,50' } });
    // O NumberInput do Mantine devolve texto quando há zero no fim das casas decimais.
    expect(Number(saida.valores.preco_max_cent)).toBe(4500.5);
    expect(paraParametros(SCHEMA_IMOVEIS, saida.valores)).toEqual({
      finalidade: 'aluguel',
      cidades,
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
        erros={{ cidades: 'Obrigatório' }}
      />,
    );
    expect(screen.getByText('Obrigatório')).toBeInTheDocument();
    expect(entrada('Cidades')).toHaveAttribute('aria-invalid', 'true');
  });
});
