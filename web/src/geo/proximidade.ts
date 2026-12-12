// Proximidade entre a cidade de referência e a cidade de cada oferta (D115 item 6).
// Portado do Busca-rodas (`web-interface/src/utils/proximidade.js`, commit 080bdb1), com o
// limite da escala como parâmetro: lá era fixo em 2.000 km (veículos); aqui cada uso diz o seu.
// Funções puras, sem React e sem rede: a tabela de municípios chega por parâmetro.

const RAIO_TERRA_KM = 6371;

/** Linha de `municipios.json`: `[nome, UF, latitude, longitude]`. */
export type LinhaMunicipio = [nome: string, uf: string, lat: number, lon: number];

export interface Municipio {
  nome: string;
  uf: string;
  lat: number;
  lon: number;
}

export type IndiceMunicipios = Map<string, Municipio>;

export interface Proximidade {
  km: number;
  /** Cor da barra. */
  cor: string;
  /** Cor do texto (mais escura, para ler sobre branco). */
  corTexto: string;
  rotulo: string;
}

/** Chave comparável: sem acento, minúscula, espaços colapsados. */
export const normalizarNome = (texto: unknown): string =>
  String(texto ?? '')
    .normalize('NFD')
    .replace(/[̀-ͯ]/g, '')
    .toLowerCase()
    .replace(/\s+/g, ' ')
    .trim();

const grau = (g: number): number => (g * Math.PI) / 180;

/** Distância em km entre dois pontos (fórmula de Haversine). */
export function distanciaKm(lat1: number, lon1: number, lat2: number, lon2: number): number {
  const dLat = grau(lat2 - lat1);
  const dLon = grau(lon2 - lon1);
  const a =
    Math.sin(dLat / 2) ** 2 + Math.cos(grau(lat1)) * Math.cos(grau(lat2)) * Math.sin(dLon / 2) ** 2;
  return 2 * RAIO_TERRA_KM * Math.asin(Math.min(1, Math.sqrt(a)));
}

/**
 * Cor (HSL) da distância: verde perto, amarelo no meio, vermelho em `limiteKm` ou mais; contínua.
 * Matiz HSL: 120 verde, 60 amarelo, 0 vermelho. Luminosidade menor escurece a cor (texto).
 */
export function corDaDistancia(km: number, limiteKm: number, luminosidade = 45): string {
  const t = Math.min(1, Math.max(0, km) / limiteKm);
  const matiz = Math.round(120 * (1 - t));
  return `hsl(${matiz} 75% ${luminosidade}%)`;
}

/** Rótulo curto para a distância: "0 km", "212 km", "1.603 km". */
export function rotuloDistancia(km: number): string {
  return `${Math.round(km).toLocaleString('pt-BR')} km`;
}

/** Índice (cidade normalizada + UF) → município, para busca O(1). */
export function criarIndice(municipios: readonly LinhaMunicipio[]): IndiceMunicipios {
  const indice: IndiceMunicipios = new Map();
  for (const [nome, uf, lat, lon] of municipios) {
    indice.set(`${normalizarNome(nome)}|${uf}`, { nome, uf, lat, lon });
  }
  return indice;
}

/** Município pelo nome e UF (ex.: 'Mateus Leme', 'MG'), ou null. */
export function buscarMunicipio(
  indice: IndiceMunicipios | null | undefined,
  nome: string | null | undefined,
  uf: string | null | undefined,
): Municipio | null {
  if (!indice || !nome || !uf) return null;
  return indice.get(`${normalizarNome(nome)}|${String(uf).toUpperCase()}`) ?? null;
}

/**
 * Distância da oferta até a cidade de referência, com cor na escala até `limiteKm`.
 * Oferta sem cidade ou UF, ou com cidade fora da tabela, fica sem cor (null).
 */
export function proximidadeDoAnuncio(
  item: { cidade?: string | null; uf?: string | null },
  referencia: Pick<Municipio, 'lat' | 'lon'> | null | undefined,
  indice: IndiceMunicipios | null | undefined,
  limiteKm: number,
): Proximidade | null {
  if (!referencia || !indice) return null;
  const destino = buscarMunicipio(indice, item.cidade, item.uf);
  if (!destino) return null;
  const km = distanciaKm(referencia.lat, referencia.lon, destino.lat, destino.lon);
  return {
    km,
    cor: corDaDistancia(km, limiteKm),
    corTexto: corDaDistancia(km, limiteKm, 33),
    rotulo: rotuloDistancia(km),
  };
}
