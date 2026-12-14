// Link das notificações de novidades: `/?monitoramento={id}` abre a lista de ofertas desse
// monitoramento (D124, contrato `data.url`). Sem roteador (D115 item 13): o App lê o parâmetro
// ao abrir e o Painel o consome depois da autenticação, tirando-o da URL.

export const PARAMETRO_MONITORAMENTO = 'monitoramento';

/** Id do monitoramento no parâmetro da URL, ou `null` se ausente ou inválido. */
export function lerMonitoramentoDaUrl(search: string = window.location.search): number | null {
  const valor = new URLSearchParams(search).get(PARAMETRO_MONITORAMENTO);
  if (valor === null || !/^\d+$/.test(valor.trim())) return null;
  const id = Number(valor.trim());
  return Number.isSafeInteger(id) && id > 0 ? id : null;
}

/** Tira o parâmetro da URL sem recarregar nem criar entrada no histórico. */
export function limparMonitoramentoDaUrl(): void {
  const url = new URL(window.location.href);
  if (!url.searchParams.has(PARAMETRO_MONITORAMENTO)) return;
  url.searchParams.delete(PARAMETRO_MONITORAMENTO);
  window.history.replaceState(window.history.state, '', `${url.pathname}${url.search}${url.hash}`);
}
