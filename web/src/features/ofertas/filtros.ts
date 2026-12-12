// Filtros da lista de ofertas no front (D112 item 6, D115 item 9): UF e preço, sobre a lista
// inteira (todas as páginas). Sem distância (D119 item 1). Funções puras.

import type { Oferta } from '../../api/servicos';

export interface Filtros {
  uf: string | null;
  /** Faixa do preço do filtro (`precoDoFiltro`), em centavos. */
  precoMinCent: number | null;
  precoMaxCent: number | null;
}

export const FILTROS_VAZIOS: Filtros = {
  uf: null,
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

export function filtrarOfertas(ofertas: readonly Oferta[], filtros: Filtros): Oferta[] {
  return ofertas.filter((oferta) => {
    if (filtros.uf && oferta.uf !== filtros.uf) return false;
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
