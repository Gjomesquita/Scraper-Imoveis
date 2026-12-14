// Hora da execução diária: a tela usa a hora local e o banco grava minutos desde 00:00 UTC
// (D108 item 1, D38). Fuso como `getTimezoneOffset`: UTC−3 (Brasília) = 180.
import {
  FREQUENCIAS,
  horaLocalParaUtcMin,
  horaParaMinutos,
  minutosParaHora,
  rotuloFrequencia,
  utcMinParaHoraLocal,
} from './agenda';

const BRASILIA = 180;
const ACRE = 300;
const UTC = 0;
const TOQUIO = -540;

describe('hora da execução diária', () => {
  it('lê e escreve HH:MM', () => {
    expect(horaParaMinutos('08:00')).toBe(480);
    expect(horaParaMinutos('8:05')).toBe(485);
    expect(horaParaMinutos('23:59')).toBe(1439);
    expect(horaParaMinutos('24:00')).toBeNull();
    expect(horaParaMinutos('12:60')).toBeNull();
    expect(horaParaMinutos('meio-dia')).toBeNull();
    expect(minutosParaHora(0)).toBe('00:00');
    expect(minutosParaHora(1439)).toBe('23:59');
  });

  it('converte hora local para UTC', () => {
    expect(horaLocalParaUtcMin('08:00', BRASILIA)).toBe(11 * 60);
    expect(horaLocalParaUtcMin('08:00', UTC)).toBe(8 * 60);
    expect(horaLocalParaUtcMin('08:00', ACRE)).toBe(13 * 60);
    expect(horaLocalParaUtcMin('xx', BRASILIA)).toBeNull();
  });

  it('vira o dia quando precisa', () => {
    // 22:30 em Brasília é 01:30 UTC do dia seguinte
    expect(horaLocalParaUtcMin('22:30', BRASILIA)).toBe(90);
    // 07:00 em Tóquio é 22:00 UTC do dia anterior
    expect(horaLocalParaUtcMin('07:00', TOQUIO)).toBe(22 * 60);
    expect(utcMinParaHoraLocal(90, BRASILIA)).toBe('22:30');
    expect(utcMinParaHoraLocal(22 * 60, TOQUIO)).toBe('07:00');
  });

  it('ida e volta dá a mesma hora em qualquer fuso', () => {
    for (const fuso of [BRASILIA, ACRE, UTC, TOQUIO, -330]) {
      for (const hora of ['00:00', '00:01', '08:00', '12:34', '20:59', '23:59']) {
        const utc = horaLocalParaUtcMin(hora, fuso);
        expect(utc).not.toBeNull();
        expect(utc).toBeGreaterThanOrEqual(0);
        expect(utc).toBeLessThanOrEqual(1439);
        expect(utcMinParaHoraLocal(utc ?? -1, fuso)).toBe(hora);
      }
    }
  });
});

describe('frequências', () => {
  it('são as da D115 item 11', () => {
    expect(FREQUENCIAS.map((f) => f.minutos)).toEqual([60, 180, 360, 720, 1440]);
  });

  it('rótulo mostra a hora local da diária', () => {
    expect(rotuloFrequencia(1440, 11 * 60, BRASILIA)).toBe('Diária às 08:00');
    expect(rotuloFrequencia(180, null, BRASILIA)).toBe('A cada 3 horas');
    expect(rotuloFrequencia(30, null, BRASILIA)).toBe('A cada 30 minutos');
    expect(rotuloFrequencia(120, null, BRASILIA)).toBe('A cada 2 horas');
  });
});
