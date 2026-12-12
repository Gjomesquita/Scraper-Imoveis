// Rotas da API usadas pela S9 (D115 item 1), tipadas pelo `types.gen.ts` (D115 item 8).
import type { SchemaVertical } from '../schema/tipos';
import type { ClienteApi, Consulta } from './client';
import type { components } from './types.gen';

type Esquemas = components['schemas'];
export type Vertical = Esquemas['VerticalSaida'];
export type Monitoramento = Esquemas['MonitoramentoSaida'];
export type NovoMonitoramento = Esquemas['MonitoramentoEntrada'];
export type AlteracaoMonitoramento = Esquemas['MonitoramentoAlteracao'];
export type EstadoMonitoramento = Monitoramento['estado'];
export type Oferta = Esquemas['OfertaSaida'];
export type ExecucaoAceita = Esquemas['ExecucaoAceita'];
export type MotivoExclusao = NonNullable<Esquemas['ExclusaoEntrada']['motivo']>;

/** Teto de `limite` nas listas (D112 item 6). */
export const LIMITE_MAXIMO = 200;

/**
 * Lê todas as páginas de uma lista (D115 item 9: os filtros ficam no front e precisam da lista
 * inteira). Para quando a página vem menor que o limite.
 */
export async function lerTodas<T>(
  cliente: ClienteApi,
  caminho: string,
  consulta: Consulta = {},
): Promise<T[]> {
  const todas: T[] = [];
  for (let deslocamento = 0; ; deslocamento += LIMITE_MAXIMO) {
    const pagina = await cliente.pedir<T[]>('GET', caminho, {
      consulta: { ...consulta, limite: LIMITE_MAXIMO, deslocamento },
    });
    todas.push(...pagina);
    if (pagina.length < LIMITE_MAXIMO) return todas;
  }
}

export const listarVerticais = (c: ClienteApi) => c.pedir<Vertical[]>('GET', '/verticais');

export const obterSchema = (c: ClienteApi, slug: string) =>
  c.pedir<SchemaVertical>('GET', `/verticais/${encodeURIComponent(slug)}/schema`);

export const listarMonitoramentos = (c: ClienteApi) =>
  lerTodas<Monitoramento>(c, '/monitoramentos');

export const criarMonitoramento = (c: ClienteApi, novo: NovoMonitoramento) =>
  c.pedir<Monitoramento>('POST', '/monitoramentos', { corpo: novo });

export const alterarMonitoramento = (c: ClienteApi, id: number, alteracao: AlteracaoMonitoramento) =>
  c.pedir<Monitoramento>('PATCH', `/monitoramentos/${id}`, { corpo: alteracao });

export const excluirMonitoramento = (c: ClienteApi, id: number) =>
  c.pedir<void>('DELETE', `/monitoramentos/${id}`);

/** 202 aceita; 409 se já roda, arquivado ou sem fonte ativa; 503 sem agendador (D111 item 3). */
export const executarMonitoramento = (c: ClienteApi, id: number) =>
  c.pedir<ExecucaoAceita>('POST', `/monitoramentos/${id}/executar`);

export const listarOfertas = (c: ClienteApi, id: number, incluirExcluidos: boolean) =>
  lerTodas<Oferta>(c, `/monitoramentos/${id}/ofertas`, { incluir_excluidos: incluirExcluidos });

export const marcarFavorito = (c: ClienteApi, id: number, anuncioId: number, favorito: boolean) =>
  c.pedir<void>('PUT', `/monitoramentos/${id}/ofertas/${anuncioId}/favorito`, {
    corpo: { favorito },
  });

export const marcarExclusao = (
  c: ClienteApi,
  id: number,
  anuncioId: number,
  excluido: boolean,
  motivo?: MotivoExclusao,
) =>
  c.pedir<void>('PUT', `/monitoramentos/${id}/ofertas/${anuncioId}/exclusao`, {
    corpo: excluido ? { excluido, motivo } : { excluido },
  });

export type BuscaEntrada = Esquemas['BuscaEntrada'];
export type BuscaSaida = Esquemas['BuscaSaida'];
export type BuscaFonte = Esquemas['BuscaFonte'];

/** Busca síncrona, sem gravar nada; 422, 409 e 503 como nas outras rotas (D111 item 4, D118). */
export const buscar = (c: ClienteApi, entrada: BuscaEntrada) =>
  c.pedir<BuscaSaida>('POST', '/busca', { corpo: entrada });
