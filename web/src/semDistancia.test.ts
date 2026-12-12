// D119 item 1: a cidade de referência e a cor de distância saíram do front. Nenhum código (fora
// dos testes) usa os nomes da distância nem os campos de referência do monitoramento.

const fontes = import.meta.glob<string>(['./**/*.{ts,tsx}', '!./**/*.test.{ts,tsx}'], {
  query: '?raw',
  import: 'default',
  eager: true,
});

const PROIBIDOS =
  /\b(proximidade\w*|\w*[dD]istancia\w*|referencia_cidade|referencia_uf|corDaDistancia|LIMITE_DISTANCIA_KM)\b/;

describe('sem distância no front (D119)', () => {
  it('lê o código-fonte', () => {
    expect(Object.keys(fontes).length).toBeGreaterThan(10);
  });

  it.each(Object.entries(fontes))('%s não usa distância nem referência', (_arquivo, texto) => {
    expect(texto.match(PROIBIDOS)?.[0]).toBeUndefined();
  });
});
