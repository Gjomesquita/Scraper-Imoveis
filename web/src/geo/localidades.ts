// Regiões do Brasil (IBGE) e os nomes das UFs, portados do Busca-rodas
// (`web-interface/src/utils/localidades.js`, commit 080bdb1; D115 item 12).
// `UFS` é a escolha de UF auxiliar do widget `municipio` em lista (D120 item 6); um teste confere
// que ela é a mesma das UFs da tabela de municípios.

export interface Regiao {
  nome: string;
  ufs: readonly string[];
}

export const REGIOES: readonly Regiao[] = [
  { nome: 'Norte', ufs: ['AC', 'AM', 'AP', 'PA', 'RO', 'RR', 'TO'] },
  { nome: 'Nordeste', ufs: ['AL', 'BA', 'CE', 'MA', 'PB', 'PE', 'PI', 'RN', 'SE'] },
  { nome: 'Centro-Oeste', ufs: ['DF', 'GO', 'MS', 'MT'] },
  { nome: 'Sudeste', ufs: ['ES', 'MG', 'RJ', 'SP'] },
  { nome: 'Sul', ufs: ['PR', 'RS', 'SC'] },
];

export const NOMES_UF: Readonly<Record<string, string>> = {
  AC: 'Acre',
  AL: 'Alagoas',
  AM: 'Amazonas',
  AP: 'Amapá',
  BA: 'Bahia',
  CE: 'Ceará',
  DF: 'Distrito Federal',
  ES: 'Espírito Santo',
  GO: 'Goiás',
  MA: 'Maranhão',
  MG: 'Minas Gerais',
  MS: 'Mato Grosso do Sul',
  MT: 'Mato Grosso',
  PA: 'Pará',
  PB: 'Paraíba',
  PE: 'Pernambuco',
  PI: 'Piauí',
  PR: 'Paraná',
  RJ: 'Rio de Janeiro',
  RN: 'Rio Grande do Norte',
  RO: 'Rondônia',
  RR: 'Roraima',
  RS: 'Rio Grande do Sul',
  SC: 'Santa Catarina',
  SE: 'Sergipe',
  SP: 'São Paulo',
  TO: 'Tocantins',
};

export const regiaoDaUf = (uf: string): string | null =>
  REGIOES.find((r) => r.ufs.includes(uf))?.nome ?? null;

/** Todas as UFs das regiões, em ordem alfabética. */
export const UFS: readonly string[] = REGIOES.flatMap((r) => r.ufs).sort();
