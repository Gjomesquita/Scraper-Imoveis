import { ErroApi } from '../../api/client';

/** Mensagem do erro da rota; o 503 explica que falta o agendador no processo (D111, D118 item 3). */
export function mensagemDeErroDaBusca(e: unknown): string {
  if (e instanceof ErroApi && e.status === 503)
    return `A busca avulsa precisa do agendador ligado no processo da API (${e.message})`;
  return e instanceof Error ? e.message : String(e);
}
