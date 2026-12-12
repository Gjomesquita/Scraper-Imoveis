import { useEffect, useMemo, useState } from 'react';

import { criarIndice, type IndiceMunicipios, type LinhaMunicipio } from './proximidade';

// Tabela de municípios (dados/municipios.json; origem em dados/README.md), carregada só quando
// algum componente precisa dela. Portado do Busca-rodas (`hooks/useMunicipios.js`, 080bdb1).

let carga: Promise<LinhaMunicipio[]> | null = null;

/** Carrega a tabela uma vez por sessão (importação dinâmica: vira um pedaço separado no build). */
export function carregarMunicipios(): Promise<LinhaMunicipio[]> {
  carga ??= import('./dados/municipios.json').then((m) => m.default as LinhaMunicipio[]);
  return carga;
}

export interface Municipios {
  municipios: LinhaMunicipio[] | null;
  indice: IndiceMunicipios | null;
}

export function useMunicipios(): Municipios {
  const [municipios, setMunicipios] = useState<LinhaMunicipio[] | null>(null);

  useEffect(() => {
    let cancelado = false;
    void carregarMunicipios().then((m) => {
      if (!cancelado) setMunicipios(m);
    });
    return () => {
      cancelado = true;
    };
  }, []);

  const indice = useMemo(() => (municipios ? criarIndice(municipios) : null), [municipios]);
  return { municipios, indice };
}
