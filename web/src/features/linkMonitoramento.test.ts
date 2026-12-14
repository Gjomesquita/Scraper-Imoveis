// Leitura do parâmetro do link das notificações (D124, `data.url` = `/?monitoramento={id}`).
import { lerMonitoramentoDaUrl } from './linkMonitoramento';

describe('lerMonitoramentoDaUrl', () => {
  it('lê o id inteiro positivo', () => {
    expect(lerMonitoramentoDaUrl('?monitoramento=7')).toBe(7);
    expect(lerMonitoramentoDaUrl('?x=1&monitoramento=42')).toBe(42);
  });

  it('ausente ou inválido: null', () => {
    for (const busca of ['', '?outro=1', '?monitoramento=', '?monitoramento=0', '?monitoramento=-3', '?monitoramento=1.5', '?monitoramento=abc']) {
      expect(lerMonitoramentoDaUrl(busca)).toBeNull();
    }
  });
});
