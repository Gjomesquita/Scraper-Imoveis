import type { Oferta } from '../../api/servicos';
import { criarIndice } from '../../geo/proximidade';
import { comDistancia, FILTROS_VAZIOS, filtrarOfertas, precoPrincipal, ufsDaLista } from './filtros';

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

const indice = criarIndice([
  ['São Paulo', 'SP', -23.5505, -46.6333],
  ['Campinas', 'SP', -22.9056, -47.0608],
  ['Belo Horizonte', 'MG', -19.9167, -43.9345],
]);
const referencia = { nome: 'São Paulo', uf: 'SP', lat: -23.5505, lon: -46.6333 };

const ofertas: Oferta[] = [
  { ...base, anuncio_id: 1 },
  { ...base, anuncio_id: 2, cidade: 'Campinas', preco_aluguel_cent: 200000 },
  {
    ...base,
    anuncio_id: 3,
    uf: 'MG',
    cidade: 'Belo Horizonte',
    finalidade: 'venda',
    preco_aluguel_cent: null,
    preco_venda_cent: 50000000,
  },
  { ...base, anuncio_id: 4, cidade: null, preco_aluguel_cent: null },
];
const linhas = comDistancia(ofertas, referencia, indice);
const ids = (f: Partial<typeof FILTROS_VAZIOS>) =>
  filtrarOfertas(linhas, { ...FILTROS_VAZIOS, ...f }).map((l) => l.oferta.anuncio_id);

describe('filtros da lista de ofertas', () => {
  it('preço principal é o da finalidade', () => {
    expect(precoPrincipal(ofertas[0] as Oferta)).toBe(300000);
    expect(precoPrincipal(ofertas[2] as Oferta)).toBe(50000000);
  });

  it('distância com a escala de 100 km', () => {
    expect(linhas[0]?.proximidade?.rotulo).toBe('0 km');
    expect(linhas[1]?.proximidade?.km).toBeGreaterThan(80);
    expect(linhas[2]?.proximidade?.cor).toBe('hsl(0 75% 45%)');
    expect(linhas[3]?.proximidade).toBeNull();
  });

  it('sem filtro, tudo; por UF; por distância; por preço', () => {
    expect(ids({})).toEqual([1, 2, 3, 4]);
    expect(ids({ uf: 'MG' })).toEqual([3]);
    expect(ids({ distanciaMaxKm: 100 })).toEqual([1, 2]);
    expect(ids({ precoMinCent: 250000, precoMaxCent: 400000 })).toEqual([1]);
    expect(ids({ precoMinCent: 1000000 })).toEqual([3]);
  });

  it('UFs da lista em ordem, sem repetir', () => {
    expect(ufsDaLista(ofertas)).toEqual(['MG', 'SP']);
  });
});
