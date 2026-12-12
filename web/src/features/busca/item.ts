// Adapta o item da vertical (formato da D51/D52: nomes das colunas, `atributos` aninhado) à
// apresentação da lista de ofertas (D118 item 2). A busca avulsa não grava nada: não há
// `anuncio_id`, datas, favorito nem exclusão.

import type { Oferta } from '../../api/servicos';

type Bruto = Record<string, unknown>;

const texto = (v: unknown): string | null => (typeof v === 'string' && v.trim() ? v : null);
const numero = (v: unknown): number | null =>
  typeof v === 'number' && Number.isFinite(v) ? v : null;
const objeto = (v: unknown): Bruto =>
  v && typeof v === 'object' && !Array.isArray(v) ? (v as Bruto) : {};

/** Item da vertical -> forma de `Oferta`; `indice` vira a chave (`anuncio_id`) na lista. */
export function itemParaOferta(item: Bruto, indice: number): Oferta {
  const atributos = objeto(item.atributos);
  const finalidade = texto(item.finalidade);
  const codigo = item.codigo_na_fonte;
  return {
    anuncio_id: indice,
    fonte_slug: texto(item.fonte) ?? '',
    codigo_na_fonte: typeof codigo === 'number' ? String(codigo) : (texto(codigo) ?? ''),
    link: texto(item.link) ?? '',
    titulo: texto(item.titulo) ?? '(sem título)',
    finalidade,
    preco_venda_cent: numero(item.preco_venda_cent),
    preco_aluguel_cent: numero(item.preco_aluguel_cent),
    condominio_cent: numero(atributos.condominio_cent),
    iptu_cent: numero(atributos.iptu_cent),
    total_mensal_cent: numero(item.total_mensal_cent),
    // O item não traz `total_completo` (a plataforma o deriva ao gravar); fica sem aviso.
    total_completo: null,
    uf: texto(item.uf),
    cidade: texto(item.cidade),
    bairro: texto(item.bairro),
    tipo_imovel: texto(atributos.tipo_imovel),
    area_m2: numero(atributos.area_m2),
    quartos: numero(atributos.quartos),
    banheiros: numero(atributos.banheiros),
    vagas: numero(atributos.vagas),
    primeira_vez: '',
    ultima_vez: '',
    favorito: false,
    excluido: false,
    motivo_exclusao: null,
  };
}
