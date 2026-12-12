// D115 item 12: as UFs portadas do Busca-rodas são a escolha de UF auxiliar do widget
// `municipio` em lista (D120 item 6) e não podem divergir das UFs da tabela de municípios.
import municipios from './dados/municipios.json';
import { NOMES_UF, REGIOES, regiaoDaUf, UFS } from './localidades';
import type { LinhaMunicipio } from './useMunicipios';

const ufsDaTabela = [...new Set((municipios as LinhaMunicipio[]).map(([, uf]) => uf))].sort();

describe('localidades', () => {
  it('a lista de UFs das regiões é a mesma da tabela de municípios', () => {
    expect(ufsDaTabela).toHaveLength(27);
    expect([...UFS]).toEqual(ufsDaTabela);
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
