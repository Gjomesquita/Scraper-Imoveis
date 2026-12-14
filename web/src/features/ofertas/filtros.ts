// Filtros da lista de ofertas no front (D112 item 6, D115 item 9): UF, cidade, tipo (D123) e
// preço, sobre a lista inteira (todas as páginas). Sem distância (D119 item 1). Funções puras.

import type { Oferta } from '../../api/servicos';

export interface Filtros {
  uf: string | null;
  /** Cidade como `chaveCidade` (UF e nome juntos, D123 item 1). */
  cidade: string | null;
  /** Tipo de imóvel (slug), D123 item 2. */
  tipo: string | null;
  /** Faixa do preço do filtro (`precoDoFiltro`), em centavos. */
  precoMinCent: number | null;
  precoMaxCent: number | null;
}

export const FILTROS_VAZIOS: Filtros = {
  uf: null,
  cidade: null,
  tipo: null,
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
    if (filtros.cidade && chaveCidade(oferta) !== filtros.cidade) return false;
    if (filtros.tipo && oferta.tipo_imovel !== filtros.tipo) return false;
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

/** Cidade da oferta como chave do filtro: UF e nome juntos (D123 item 1); `null` sem cidade. */
export const chaveCidade = (oferta: Oferta): string | null =>
  oferta.cidade ? `${oferta.uf ?? ''}|${oferta.cidade}` : null;

/** Cidades da lista ("Cidade/UF"), só as da UF dada quando houver, em ordem, sem repetir. */
export function cidadesDaLista(
  ofertas: readonly Oferta[],
  uf: string | null,
): { value: string; label: string }[] {
  const vistas = new Map<string, string>();
  for (const o of ofertas) {
    const chave = chaveCidade(o);
    if (!chave || (uf && o.uf !== uf) || vistas.has(chave)) continue;
    vistas.set(chave, o.uf ? `${o.cidade}/${o.uf}` : (o.cidade ?? ''));
  }
  return [...vistas]
    .map(([value, label]) => ({ value, label }))
    .sort((a, b) => a.label.localeCompare(b.label, 'pt-BR'));
}

/** Rótulo do tipo de imóvel, o mesmo do cartão da oferta. */
export const rotuloTipo = (tipo: string): string => tipo.charAt(0).toUpperCase() + tipo.slice(1);

/** Tipos de imóvel da lista, em ordem, sem repetir (D123 item 2). */
export function tiposDaLista(ofertas: readonly Oferta[]): { value: string; label: string }[] {
  const tipos = [
    ...new Set(ofertas.map((o) => o.tipo_imovel).filter((t): t is string => !!t)),
  ].sort();
  return tipos.map((t) => ({ value: t, label: rotuloTipo(t) }));
}

/** Filtros depois de trocar a UF: a cidade de outra UF sai (D123 item 1). */
export function comUf(filtros: Filtros, uf: string | null): Filtros {
  const cidade = filtros.cidade && uf && !filtros.cidade.startsWith(`${uf}|`) ? null : filtros.cidade;
  return { ...filtros, uf, cidade };
}
