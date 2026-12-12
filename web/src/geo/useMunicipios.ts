import { useEffect, useState } from 'react';

// Tabela de municípios (dados/municipios.json; origem em dados/README.md), carregada só quando
// algum componente precisa dela. Portado do Busca-rodas (`hooks/useMunicipios.js`, 080bdb1).
// Serve à escolha de cidades do formulário (widget `municipio`, D116 item 2, D120 item 6).

/** Linha de `municipios.json`: `[nome, UF, latitude, longitude]`. */
export type LinhaMunicipio = [nome: string, uf: string, lat: number, lon: number];

let carga: Promise<LinhaMunicipio[]> | null = null;

/** Carrega a tabela uma vez por sessão (importação dinâmica: vira um pedaço separado no build). */
export function carregarMunicipios(): Promise<LinhaMunicipio[]> {
  carga ??= import('./dados/municipios.json').then((m) => m.default as LinhaMunicipio[]);
  return carga;
}

export interface Municipios {
  municipios: LinhaMunicipio[] | null;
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

  return { municipios };
}
