// Testes portados do Busca-rodas (`proximidade.test.mjs`, commit 080bdb1), agora com o limite
// como parâmetro: os casos originais usam 2.000 km; os de imóveis, 100 km (D115 item 6).
import {
  buscarMunicipio,
  corDaDistancia,
  criarIndice,
  distanciaKm,
  normalizarNome,
  proximidadeDoAnuncio,
  rotuloDistancia,
  type LinhaMunicipio,
} from './proximidade';

const LIMITE_BUSCA_RODAS = 2000;
const LIMITE_IMOVEIS = 100;

const MUNICIPIOS: LinhaMunicipio[] = [
  ['São Paulo', 'SP', -23.5505, -46.6333],
  ['Mateus Leme', 'MG', -19.9875, -44.4311],
  ['Salvador', 'BA', -12.9714, -38.5014],
  ['Cubatão', 'SP', -23.8945, -46.4256],
  ['Brasília', 'DF', -15.7939, -47.8828],
  ['Campinas', 'SP', -22.9056, -47.0608],
];
const indice = criarIndice(MUNICIPIOS);
const minha = { nome: 'São Paulo', uf: 'SP', lat: -23.5505, lon: -46.6333 };

const matiz = (cor: string): number => Number(/hsl\((\d+)/.exec(cor)?.[1]);
const luz = (cor: string): number => Number(/ (\d+)%\)$/.exec(cor)?.[1]);

describe('proximidade', () => {
  it('normaliza acentos, caixa e espaços', () => {
    expect(normalizarNome('  São   Paulo ')).toBe('sao paulo');
    expect(normalizarNome('CUBATÃO')).toBe('cubatao');
    expect(normalizarNome(null)).toBe('');
  });

  it('distância de Haversine: mesmo ponto e ida e volta', () => {
    expect(Math.round(distanciaKm(-23.5, -46.6, -23.5, -46.6))).toBe(0);
    const ida = distanciaKm(-23.5505, -46.6333, -12.9714, -38.5014);
    const volta = distanciaKm(-12.9714, -38.5014, -23.5505, -46.6333);
    expect(Math.abs(ida - volta)).toBeLessThan(1e-9);
    // São Paulo - Salvador: cerca de 1.455 km em linha reta
    expect(ida).toBeGreaterThan(1440);
    expect(ida).toBeLessThan(1470);
  });

  it('com limite de 2.000 km: verde perto, amarela no meio, vermelha longe', () => {
    const cor = (km: number) => corDaDistancia(km, LIMITE_BUSCA_RODAS);
    expect(matiz(cor(0))).toBe(120);
    expect(matiz(cor(200))).toBeGreaterThan(100);
    expect(matiz(cor(1000))).toBe(60);
    expect(matiz(cor(1600))).toBeLessThan(40);
    expect(matiz(cor(9999))).toBe(0);
    expect(matiz(cor(100))).toBeGreaterThan(matiz(cor(500)));
  });

  it('com limite de 100 km (imóveis): amarela em 50 km, vermelha a partir de 100 km', () => {
    const cor = (km: number) => corDaDistancia(km, LIMITE_IMOVEIS);
    expect(matiz(cor(0))).toBe(120);
    expect(matiz(cor(10))).toBe(108);
    expect(matiz(cor(50))).toBe(60);
    expect(matiz(cor(100))).toBe(0);
    expect(matiz(cor(450))).toBe(0);
    expect(matiz(cor(-5))).toBe(120);
  });

  it('luminosidade menor escurece o texto', () => {
    expect(luz(corDaDistancia(1000, LIMITE_BUSCA_RODAS, 45))).toBe(45);
    expect(luz(corDaDistancia(1000, LIMITE_BUSCA_RODAS, 33))).toBe(33);
  });

  it('rótulo em pt-BR com separador de milhar', () => {
    expect(rotuloDistancia(0.4)).toBe('0 km');
    expect(rotuloDistancia(212.6)).toBe('213 km');
    expect(rotuloDistancia(1603)).toBe('1.603 km');
  });

  it('busca de município ignora acento e caixa', () => {
    expect(buscarMunicipio(indice, 'CUBATAO', 'sp')?.nome).toBe('Cubatão');
    expect(buscarMunicipio(indice, 'Mateus Leme', 'MG')?.uf).toBe('MG');
    expect(buscarMunicipio(indice, 'Cidade Inexistente', 'SP')).toBeNull();
    expect(buscarMunicipio(indice, 'Salvador', 'SP')).toBeNull();
    expect(buscarMunicipio(indice, null, 'SP')).toBeNull();
  });

  it('oferta: calcula distância, cor e rótulo', () => {
    const p = proximidadeDoAnuncio({ cidade: 'Cubatão', uf: 'SP' }, minha, indice, LIMITE_BUSCA_RODAS);
    const esperado = Math.round(distanciaKm(-23.5505, -46.6333, -23.8945, -46.4256));
    expect(p?.rotulo).toBe(`${esperado} km`);
    expect(p?.cor).toMatch(/^hsl\(/);
  });

  it('o mesmo par de cidades esquenta mais com o limite de imóveis', () => {
    const campinas = { cidade: 'Campinas', uf: 'SP' };
    const largo = proximidadeDoAnuncio(campinas, minha, indice, LIMITE_BUSCA_RODAS);
    const curto = proximidadeDoAnuncio(campinas, minha, indice, LIMITE_IMOVEIS);
    expect(largo?.km).toBeCloseTo(curto?.km ?? 0);
    // ~84 km: quase verde na escala de 2.000 km, laranja na de 100 km
    expect(matiz(largo?.cor ?? '')).toBeGreaterThan(110);
    expect(matiz(curto?.cor ?? '')).toBeLessThan(30);
  });

  it('oferta sem cidade, sem UF ou com cidade fora da tabela fica sem cor', () => {
    const p = (item: { cidade: string | null; uf: string | null }) =>
      proximidadeDoAnuncio(item, minha, indice, LIMITE_IMOVEIS);
    expect(p({ cidade: null, uf: 'SP' })).toBeNull();
    expect(p({ cidade: 'Mateus Leme', uf: null })).toBeNull();
    expect(p({ cidade: 'Bairro X', uf: 'SP' })).toBeNull();
  });

  it('sem cidade de referência ou sem tabela: nenhuma cor', () => {
    const salvador = { cidade: 'Salvador', uf: 'BA' };
    expect(proximidadeDoAnuncio(salvador, null, indice, LIMITE_IMOVEIS)).toBeNull();
    expect(proximidadeDoAnuncio(salvador, minha, null, LIMITE_IMOVEIS)).toBeNull();
  });
});
