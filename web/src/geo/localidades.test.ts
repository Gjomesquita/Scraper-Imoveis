// D115 item 12: as UFs portadas do Busca-rodas não podem divergir das do schema da vertical
// (`x-ui.opcoes` de `uf`, que sai de `UFS` da validação, D116 item 3).
import { SCHEMA_IMOVEIS } from '../test/schema';
import { NOMES_UF, REGIOES, regiaoDaUf, UFS } from './localidades';

const ufsDoSchema = (SCHEMA_IMOVEIS.properties.uf?.['x-ui']?.opcoes ?? []).map((o) => o.valor);

describe('localidades', () => {
  it('a lista de UFs das regiões é a mesma do schema de imóveis', () => {
    expect(ufsDoSchema).toHaveLength(27);
    expect([...UFS]).toEqual([...ufsDoSchema].sort());
  });

  it('cada UF está em uma região só e tem nome', () => {
    const todas = REGIOES.flatMap((r) => r.ufs);
    expect(new Set(todas).size).toBe(todas.length);
    expect(Object.keys(NOMES_UF).sort()).toEqual([...UFS]);
  });

  it('acha a região da UF', () => {
    expect(regiaoDaUf('SP')).toBe('Sudeste');
    expect(regiaoDaUf('DF')).toBe('Centro-Oeste');
    expect(regiaoDaUf('XX')).toBeNull();
  });
});
