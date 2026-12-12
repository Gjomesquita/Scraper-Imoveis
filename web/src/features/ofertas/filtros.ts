// Filtros da lista de ofertas no front (D112 item 6, D115 item 9): UF, distância e preço, sobre
// a lista inteira (todas as páginas). Funções puras.

import type { Oferta } from '../../api/servicos';
import {
  proximidadeDoAnuncio,
  type IndiceMunicipios,
  type Municipio,
  type Proximidade,
} from '../../geo/proximidade';

/** Limite da escala de cor de distância para imóveis (D115 item 6). */
export const LIMITE_DISTANCIA_KM = 100;

export interface Filtros {
  uf: string | null;
  /** Distância máxima em km até a cidade de referência; oferta sem distância sai do filtro. */
  distanciaMaxKm: number | null;
  /** Faixa do preço do filtro (`precoDoFiltro`), em centavos. */
  precoMinCent: number | null;
  precoMaxCent: number | null;
}

export const FILTROS_VAZIOS: Filtros = {
  uf: null,
  distanciaMaxKm: null,
  precoMinCent: null,
  precoMaxCent: null,
};

/** Preço principal da oferta: o da finalidade dela (D32); sem finalidade, o que houver. */
export function precoPrincipal(oferta: Oferta): number | null {
  if (oferta.finalidade === 'aluguel') return oferta.preco_aluguel_cent;
  if (oferta.finalidade === 'venda') return oferta.preco_venda_cent;
  return oferta.preco_aluguel_cent ?? oferta.preco_venda_cent;
}

/**
 * Preço que o filtro de preço compara (D117 item 2): na compra, o de venda; no aluguel, o total
 * mensal (aluguel, condomínio e IPTU) quando houver, senão o aluguel. Sem finalidade, o que houver.
 */
export function precoDoFiltro(oferta: Oferta): number | null {
  if (oferta.finalidade === 'venda') return oferta.preco_venda_cent;
  const aluguel = oferta.total_mensal_cent ?? oferta.preco_aluguel_cent;
  if (oferta.finalidade === 'aluguel') return aluguel;
  return aluguel ?? oferta.preco_venda_cent;
}

export interface OfertaComDistancia {
  oferta: Oferta;
  proximidade: Proximidade | null;
}

/** Junta a distância (cidade e UF da oferta contra a referência, D114 item 2). */
export function comDistancia(
  ofertas: readonly Oferta[],
  referencia: Municipio | null,
  indice: IndiceMunicipios | null,
): OfertaComDistancia[] {
  return ofertas.map((oferta) => ({
    oferta,
    proximidade: proximidadeDoAnuncio(oferta, referencia, indice, LIMITE_DISTANCIA_KM),
  }));
}

export function filtrarOfertas(
  linhas: readonly OfertaComDistancia[],
  filtros: Filtros,
): OfertaComDistancia[] {
  return linhas.filter(({ oferta, proximidade }) => {
    if (filtros.uf && oferta.uf !== filtros.uf) return false;
    if (filtros.distanciaMaxKm !== null) {
      if (!proximidade || proximidade.km > filtros.distanciaMaxKm) return false;
    }
    if (filtros.precoMinCent !== null || filtros.precoMaxCent !== null) {
      const preco = precoDoFiltro(oferta);
      if (preco === null) return false;
      if (filtros.precoMinCent !== null && preco < filtros.precoMinCent) return false;
      if (filtros.precoMaxCent !== null && preco > filtros.precoMaxCent) return false;
    }
    return true;
  });
}

/** UFs presentes na lista, em ordem, para o filtro. */
export const ufsDaLista = (ofertas: readonly Oferta[]): string[] =>
  [...new Set(ofertas.map((o) => o.uf).filter((uf): uf is string => !!uf))].sort();
