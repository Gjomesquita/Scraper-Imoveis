// Frequências da tela e a hora da execução diária (D115 item 11, D108 item 1, D38).
// `hora_diario_min` é gravado em minutos desde 00:00 UTC; a tela mostra e recebe a hora local.

export const FREQUENCIA_DIARIA = 1440;

export interface Frequencia {
  minutos: number;
  rotulo: string;
}

/** As frequências oferecidas na criação (D115 item 11). */
export const FREQUENCIAS: readonly Frequencia[] = [
  { minutos: 60, rotulo: 'A cada 1 hora' },
  { minutos: 180, rotulo: 'A cada 3 horas' },
  { minutos: 360, rotulo: 'A cada 6 horas' },
  { minutos: 720, rotulo: 'A cada 12 horas' },
  { minutos: FREQUENCIA_DIARIA, rotulo: 'Diária' },
];

const MINUTOS_NO_DIA = 1440;
const modDia = (m: number) => ((m % MINUTOS_NO_DIA) + MINUTOS_NO_DIA) % MINUTOS_NO_DIA;

/**
 * Diferença UTC − local em minutos, como `Date.prototype.getTimezoneOffset` (180 em UTC−3).
 * Usa a data de hoje: o Brasil não tem horário de verão desde 2019 (D108 item 1).
 */
export const fusoAtual = (): number => new Date().getTimezoneOffset();

const doisDigitos = (n: number) => String(n).padStart(2, '0');

/** "HH:MM" → minutos desde 00:00; `null` se o texto não é uma hora válida. */
export function horaParaMinutos(hora: string): number | null {
  const m = /^(\d{1,2}):(\d{2})$/.exec(hora.trim());
  if (!m) return null;
  const h = Number(m[1]);
  const min = Number(m[2]);
  if (h > 23 || min > 59) return null;
  return h * 60 + min;
}

/** Minutos desde 00:00 → "HH:MM". */
export const minutosParaHora = (minutos: number): string => {
  const m = modDia(minutos);
  return `${doisDigitos(Math.floor(m / 60))}:${doisDigitos(m % 60)}`;
};

/** Hora local da tela ("HH:MM") → `hora_diario_min` em UTC. */
export function horaLocalParaUtcMin(hora: string, fuso: number = fusoAtual()): number | null {
  const local = horaParaMinutos(hora);
  return local === null ? null : modDia(local + fuso);
}

/** `hora_diario_min` em UTC → hora local da tela ("HH:MM"). */
export const utcMinParaHoraLocal = (utcMin: number, fuso: number = fusoAtual()): string =>
  minutosParaHora(utcMin - fuso);

/** Rótulo da frequência na lista; fora dos presets, em minutos ou horas. */
export function rotuloFrequencia(
  frequenciaMin: number,
  horaDiarioMin: number | null | undefined,
  fuso: number = fusoAtual(),
): string {
  if (frequenciaMin === FREQUENCIA_DIARIA) {
    return horaDiarioMin === null || horaDiarioMin === undefined
      ? 'Diária'
      : `Diária às ${utcMinParaHoraLocal(horaDiarioMin, fuso)}`;
  }
  const preset = FREQUENCIAS.find((f) => f.minutos === frequenciaMin);
  if (preset) return preset.rotulo;
  if (frequenciaMin % 60 === 0) return `A cada ${frequenciaMin / 60} horas`;
  return `A cada ${frequenciaMin} minutos`;
}
