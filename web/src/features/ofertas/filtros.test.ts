import type { Oferta } from '../../api/servicos';
import {
  FILTROS_VAZIOS,
  cidadesDaLista,
  comUf,
  filtrarOfertas,
  precoDoFiltro,
  precoPrincipal,
  tiposDaLista,
  ufsDaLista,
} from './filtros';

const base: Oferta = {
  anuncio_id: 1,
  fonte_slug: 'olx-imoveis',
  codigo_na_fonte: '1',
  link: 'https://exemplo.invalid/1',
  titulo: 'Oferta',
  finalidade: 'aluguel',
  preco_venda_cent: null,
  preco_aluguel_cent: 300000,
  condominio_cent: null,
  iptu_cent: null,
  total_mensal_cent: 300000,
  total_completo: false,
  uf: 'SP',
  cidade: 'São Paulo',
  bairro: null,
  tipo_imovel: 'apartamento',
  area_m2: null,
  quartos: null,
  banheiros: null,
  vagas: null,
  primeira_vez: '2026-12-01T10:00:00Z',
  ultima_vez: '2026-12-02T10:00:00Z',
  favorito: false,
  excluido: false,
  motivo_exclusao: null,
};

// Totais como a coluna gerada do banco (0001_inicial.sql): aluguel + condomínio + IPTU, só
// quando há aluguel.
const ofertas: Oferta[] = [
  {
    ...base,
    anuncio_id: 1,
    condominio_cent: 50000,
    iptu_cent: 10000,
    total_mensal_cent: 360000,
    total_completo: true,
  },
  {
    ...base,
    anuncio_id: 2,
    cidade: 'Campinas',
    preco_aluguel_cent: 200000,
    total_mensal_cent: 200000,
  },
  {
    ...base,
    anuncio_id: 3,
    uf: 'MG',
    cidade: 'Belo Horizonte',
    finalidade: 'venda',
    preco_aluguel_cent: null,
    preco_venda_cent: 50000000,
    total_mensal_cent: null,
    total_completo: null,
  },
  {
    ...base,
    anuncio_id: 4,
    cidade: null,
    preco_aluguel_cent: null,
    total_mensal_cent: null,
    total_completo: null,
  },
];
const ids = (f: Partial<typeof FILTROS_VAZIOS>) =>
  filtrarOfertas(ofertas, { ...FILTROS_VAZIOS, ...f }).map((o) => o.anuncio_id);

describe('filtros da lista de ofertas', () => {
  it('preço principal é o da finalidade', () => {
    expect(precoPrincipal(ofertas[0] as Oferta)).toBe(300000);
    expect(precoPrincipal(ofertas[2] as Oferta)).toBe(50000000);
  });

  it('sem filtro, tudo; por UF; por preço', () => {
    expect(ids({})).toEqual([1, 2, 3, 4]);
    expect(ids({ uf: 'MG' })).toEqual([3]);
    // D119 item 1: sem filtro de distância.
    expect(Object.keys(FILTROS_VAZIOS).sort()).toEqual([
      'cidade',
      'precoMaxCent',
      'precoMinCent',
      'tipo',
      'uf',
    ]);
    expect(ids({ precoMinCent: 250000, precoMaxCent: 400000 })).toEqual([1]);
    expect(ids({ precoMinCent: 1000000 })).toEqual([3]);
  });

  it('preço do filtro: total mensal no aluguel, aluguel sem total, venda na compra (D117)', () => {
    const [aluguel, , venda] = ofertas as [Oferta, Oferta, Oferta];
    expect(precoDoFiltro(aluguel)).toBe(360000);
    expect(precoDoFiltro({ ...aluguel, total_mensal_cent: null })).toBe(300000);
    expect(precoDoFiltro(venda)).toBe(50000000);
    // Venda com aluguel e total informados continua pelo preço de venda.
    expect(
      precoDoFiltro({ ...venda, preco_aluguel_cent: 100000, total_mensal_cent: 100000 }),
    ).toBe(50000000);
  });

  it('a faixa de preço do aluguel compara o total mensal, não só o aluguel', () => {
    // Oferta 1: aluguel R$ 3.000 dentro do teto, total R$ 3.600 acima dele.
    expect(ids({ precoMaxCent: 320000 })).toEqual([2]);
    expect(ids({ precoMinCent: 350000, precoMaxCent: 370000 })).toEqual([1]);
    expect(ids({ precoMaxCent: 50000000 })).toEqual([1, 2, 3]);
  });

  it('UFs da lista em ordem, sem repetir', () => {
    expect(ufsDaLista(ofertas)).toEqual(['MG', 'SP']);
  });

  it('por cidade, comparando UF e nome juntos (D123 item 1)', () => {
    expect(ids({ cidade: 'SP|Campinas' })).toEqual([2]);
    expect(ids({ cidade: 'MG|Belo Horizonte' })).toEqual([3]);
    // Mesmo nome em outra UF não passa.
    expect(ids({ cidade: 'MG|Campinas' })).toEqual([]);
  });

  it('cidades da lista como "Cidade/UF", em ordem, filtradas pela UF', () => {
    const lista = [...ofertas, { ...base, anuncio_id: 5, uf: 'GO', cidade: 'Campinas' }];
    expect(cidadesDaLista(lista, null)).toEqual([
      { value: 'MG|Belo Horizonte', label: 'Belo Horizonte/MG' },
      { value: 'GO|Campinas', label: 'Campinas/GO' },
      { value: 'SP|Campinas', label: 'Campinas/SP' },
      { value: 'SP|São Paulo', label: 'São Paulo/SP' },
    ]);
    expect(cidadesDaLista(lista, 'SP').map((c) => c.label)).toEqual([
      'Campinas/SP',
      'São Paulo/SP',
    ]);
  });

  it('trocar a UF tira a cidade de outra UF e mantém a da mesma', () => {
    const f = { ...FILTROS_VAZIOS, cidade: 'SP|Campinas' };
    expect(comUf(f, 'MG').cidade).toBeNull();
    expect(comUf(f, 'SP').cidade).toBe('SP|Campinas');
    expect(comUf(f, null).cidade).toBe('SP|Campinas');
  });

  it('por tipo de imóvel (D123 item 2)', () => {
    const lista = [
      { ...base, anuncio_id: 1, tipo_imovel: 'casa' },
      { ...base, anuncio_id: 2, tipo_imovel: 'terreno' },
      { ...base, anuncio_id: 3, tipo_imovel: 'casa' },
      { ...base, anuncio_id: 4, tipo_imovel: null },
    ];
    expect(
      filtrarOfertas(lista, { ...FILTROS_VAZIOS, tipo: 'casa' }).map((o) => o.anuncio_id),
    ).toEqual([1, 3]);
    expect(tiposDaLista(lista)).toEqual([
      { value: 'casa', label: 'Casa' },
      { value: 'terreno', label: 'Terreno' },
    ]);
  });
});
