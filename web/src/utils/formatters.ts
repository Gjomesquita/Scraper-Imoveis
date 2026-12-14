// Formatação para a tela: dinheiro (centavos, D36) e datas (ISO-8601 em UTC, D38) na hora local.

const reais = new Intl.NumberFormat('pt-BR', { style: 'currency', currency: 'BRL' });
const dataHora = new Intl.DateTimeFormat('pt-BR', { dateStyle: 'short', timeStyle: 'short' });

/** Centavos → "R$ 1.234,56"; ausente → "—". */
export function formatarCentavos(centavos: number | null | undefined): string {
  if (centavos === null || centavos === undefined) return '—';
  return reais.format(centavos / 100);
}

/** ISO UTC ("2026-12-04T10:00:00Z") → data e hora locais; ausente ou inválida → "—". */
export function formatarDataHora(iso: string | null | undefined): string {
  if (!iso) return '—';
  const data = new Date(iso);
  return Number.isNaN(data.getTime()) ? '—' : dataHora.format(data);
}

/** Número com separador pt-BR; ausente → "—". */
export function formatarNumero(valor: number | null | undefined, sufixo = ''): string {
  if (valor === null || valor === undefined) return '—';
  return `${valor.toLocaleString('pt-BR')}${sufixo}`;
}
