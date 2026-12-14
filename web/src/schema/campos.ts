// Regras puras do formulário gerado do schema da vertical (D116): que campo cada propriedade
// vira, quais opções valem agora (`so_com`), o ajuste das propriedades citadas ao marcar uma
// opção (D119 item 4), a conversão reais ↔ centavos e a montagem do objeto de parâmetros. Sem
// React; o `SchemaForm` só desenha o que sai daqui.

import type {
  DicasUi,
  Municipio,
  OpcaoUi,
  PropriedadeSchema,
  SchemaVertical,
  ValorOpcao,
} from './tipos';

export type TipoCampo =
  | 'municipio'
  | 'municipios'
  | 'escolha'
  | 'escolha_multipla'
  | 'dinheiro'
  | 'inteiro'
  | 'numero'
  | 'texto'
  | 'lista_texto'
  | 'booleano'
  | 'desconhecido';

export interface Campo {
  nome: string;
  rotulo: string;
  obrigatorio: boolean;
  tipo: TipoCampo;
  /** A propriedade sem o `anyOf: [X, null]` dos opcionais do Pydantic. */
  base: PropriedadeSchema;
  dicas: DicasUi;
}

/** Valores do formulário, na forma da interface (dinheiro em reais). */
export type Valores = Record<string, unknown>;

/** Tira o `anyOf: [X, {type: null}]` que o Pydantic gera para campo opcional. */
function desembrulhar(prop: PropriedadeSchema): PropriedadeSchema {
  if (!prop.anyOf) return prop;
  const naoNulos = prop.anyOf.filter((p) => p.type !== 'null');
  if (naoNulos.length !== 1 || !naoNulos[0]) return prop;
  return naoNulos[0];
}

function tipoDoCampo(base: PropriedadeSchema, dicas: DicasUi): TipoCampo {
  if (dicas.widget === 'municipio') {
    // D120 item 6: numa `array` (de objetos `{uf, nome}`), sem `uf_campo`, é a escolha múltipla
    // de municípios de qualquer UF. A forma da D119 (lista de nomes com `uf_campo`) saiu.
    if (base.type === 'array') return dicas.uf_campo ? 'desconhecido' : 'municipios';
    // D116: um município da UF de `uf_campo`.
    return 'municipio';
  }
  if (dicas.opcoes) return base.type === 'array' ? 'escolha_multipla' : 'escolha';
  if (dicas.unidade === 'centavos') return 'dinheiro';
  if (base.enum) return 'escolha';
  switch (base.type) {
    case 'array':
      if (base.items?.enum) return 'escolha_multipla';
      return base.items?.type === 'string' ? 'lista_texto' : 'desconhecido';
    case 'integer':
      return 'inteiro';
    case 'number':
      return 'numero';
    case 'string':
      return 'texto';
    case 'boolean':
      return 'booleano';
    default:
      return 'desconhecido';
  }
}

/** Campos na ordem das propriedades do schema. */
export function camposDoSchema(schema: SchemaVertical): Campo[] {
  const obrigatorios = new Set(schema.required ?? []);
  return Object.entries(schema.properties).map(([nome, prop]) => {
    const base = desembrulhar(prop);
    const dicas = prop['x-ui'] ?? {};
    return {
      nome,
      rotulo: prop.title ?? base.title ?? nome,
      obrigatorio: obrigatorios.has(nome),
      tipo: tipoDoCampo(base, dicas),
      base,
      dicas,
    };
  });
}

/** Todas as opções do campo: `x-ui.opcoes` prevalece sobre o `enum` (D116 item 2). */
export function opcoesDoCampo(campo: Campo): OpcaoUi[] {
  if (campo.dicas.opcoes) return campo.dicas.opcoes;
  const valores = campo.base.enum ?? campo.base.items?.enum ?? [];
  return valores.map((valor) => ({ valor, rotulo: String(valor) }));
}

/**
 * Uma opção com `so_com` só vale quando cada propriedade citada tem o valor dado. A interface
 * mostra todas as opções (`opcoesDoCampo`); marcar uma que não vale ajusta as propriedades
 * citadas (`aplicarMudanca`, D119 item 4).
 */
export function opcaoValida(opcao: OpcaoUi, valores: Valores): boolean {
  if (!opcao.so_com) return true;
  return Object.entries(opcao.so_com).every(([prop, valor]) => valores[prop] === valor);
}

export function opcoesValidas(campo: Campo, valores: Valores): OpcaoUi[] {
  return opcoesDoCampo(campo).filter((o) => opcaoValida(o, valores));
}

/** Chave de um município na interface: UF e nome juntos (o mesmo nome existe em várias UFs). */
export const chaveMunicipio = (m: Municipio): string => `${m.uf}|${m.nome}`;

/** Exibição de um município escolhido, com a UF (D120 item 6). */
export const rotuloMunicipio = (m: Municipio): string => `${m.nome}/${m.uf}`;

/**
 * Os municípios `{uf, nome}` de um valor (salvo ou da interface), na ordem, sem os itens fora do
 * formato e sem repetir o par UF e nome (D120 item 1: pares repetidos são recusados).
 */
export function comoMunicipios(valor: unknown): Municipio[] {
  if (!Array.isArray(valor)) return [];
  const vistos = new Set<string>();
  const saida: Municipio[] = [];
  for (const item of valor) {
    if (!item || typeof item !== 'object') continue;
    const { uf, nome } = item as Record<string, unknown>;
    if (typeof uf !== 'string' || typeof nome !== 'string') continue;
    const m = { uf: uf.trim().toUpperCase(), nome: nome.trim() };
    if (!m.uf || !m.nome || vistos.has(chaveMunicipio(m))) continue;
    vistos.add(chaveMunicipio(m));
    saida.push(m);
  }
  return saida;
}

/** Centavos (inteiro da API) → reais (número da interface). */
export const centavosParaReais = (centavos: number): number => centavos / 100;

/** Reais da interface → centavos inteiros para a API (D116 item 2: `reais × 100`). */
export const reaisParaCentavos = (reais: number): number => Math.round(reais * 100);

function vazio(valor: unknown): boolean {
  return (
    valor === undefined ||
    valor === null ||
    (typeof valor === 'string' && valor.trim() === '') ||
    (Array.isArray(valor) && valor.length === 0)
  );
}

function valorVazio(campo: Campo): unknown {
  switch (campo.tipo) {
    case 'escolha_multipla':
    case 'municipios':
    case 'lista_texto':
      return [];
    case 'booleano':
      return false;
    case 'dinheiro':
    case 'inteiro':
    case 'numero':
      return '';
    default:
      return null;
  }
}

/** Valores iniciais: os parâmetros salvos (centavos viram reais), o `default` ou vazio. */
export function valoresIniciais(schema: SchemaVertical, parametros: Valores = {}): Valores {
  const valores: Valores = {};
  for (const campo of camposDoSchema(schema)) {
    const salvo = parametros[campo.nome];
    const padrao = schema.properties[campo.nome]?.default;
    const origem = salvo !== undefined ? salvo : padrao;
    if (vazio(origem)) {
      valores[campo.nome] = valorVazio(campo);
    } else if (campo.tipo === 'dinheiro' && typeof origem === 'number') {
      valores[campo.nome] = centavosParaReais(origem);
    } else if (campo.tipo === 'municipios') {
      valores[campo.nome] = comoMunicipios(origem);
    } else {
      valores[campo.nome] = origem;
    }
  }
  return sanear(schema, valores);
}

/**
 * Tira das escolhas os valores que deixaram de valer por `so_com` (por exemplo, terreno ao
 * trocar a finalidade para aluguel). Devolve o mesmo objeto quando nada muda.
 */
export function sanear(schema: SchemaVertical, valores: Valores): Valores {
  let saida = valores;
  for (const campo of camposDoSchema(schema)) {
    if (campo.tipo !== 'escolha' && campo.tipo !== 'escolha_multipla') continue;
    const validos = new Set<ValorOpcao>(opcoesValidas(campo, valores).map((o) => o.valor));
    const atual = valores[campo.nome];
    if (campo.tipo === 'escolha_multipla' && Array.isArray(atual)) {
      const filtrado = atual.filter((v) => validos.has(v as ValorOpcao));
      if (filtrado.length !== atual.length) saida = { ...saida, [campo.nome]: filtrado };
    } else if (campo.tipo === 'escolha' && !vazio(atual) && !validos.has(atual as ValorOpcao)) {
      saida = { ...saida, [campo.nome]: null };
    }
  }
  return saida;
}

/** Opções marcadas na mudança de `antes` para `depois` (as que não estavam marcadas). */
function opcoesMarcadas(campo: Campo, antes: unknown, depois: unknown): OpcaoUi[] {
  if (campo.tipo !== 'escolha' && campo.tipo !== 'escolha_multipla') return [];
  const lista = (v: unknown): unknown[] => (Array.isArray(v) ? v : vazio(v) ? [] : [v]);
  const anteriores = new Set(lista(antes));
  const novas = lista(depois).filter((v) => !anteriores.has(v));
  return opcoesDoCampo(campo).filter((o) => novas.includes(o.valor));
}

/**
 * Aplica a mudança de um campo:
 * - a opção marcada cujo `so_com` não vale ajusta as propriedades citadas (D119 item 4: marcar
 *   "Terreno" escolhe "Compra");
 * - a UF trocada limpa o município que dependia dela (`uf_campo`, D116); a lista de municípios de
 *   qualquer UF (D120) não depende de outra propriedade;
 * - por fim, saneia as escolhas que deixaram de valer (`so_com`).
 */
export function aplicarMudanca(
  schema: SchemaVertical,
  valores: Valores,
  nome: string,
  valor: unknown,
): Valores {
  const campos = camposDoSchema(schema);
  const novos: Valores = { ...valores, [nome]: valor };
  const mudados = new Set<string>(valores[nome] !== valor ? [nome] : []);
  const campo = campos.find((c) => c.nome === nome);
  if (campo) {
    for (const opcao of opcoesMarcadas(campo, valores[nome], valor)) {
      for (const [prop, exigido] of Object.entries(opcao.so_com ?? {})) {
        if (novos[prop] !== exigido) {
          novos[prop] = exigido;
          mudados.add(prop);
        }
      }
    }
  }
  for (const c of campos) {
    const ufCampo = c.dicas.uf_campo;
    if (c.tipo === 'municipio' && ufCampo && mudados.has(ufCampo)) {
      novos[c.nome] = valorVazio(c);
    }
  }
  return sanear(schema, novos);
}

/** Erros que a interface acusa antes de enviar: só obrigatório vazio; o resto é do servidor. */
export function validar(schema: SchemaVertical, valores: Valores): Record<string, string> {
  const erros: Record<string, string> = {};
  for (const campo of camposDoSchema(schema)) {
    const valor = valores[campo.nome];
    const semValor = campo.tipo === 'municipios' ? comoMunicipios(valor).length === 0 : vazio(valor);
    if (campo.obrigatorio && semValor) {
      erros[campo.nome] = 'Obrigatório';
    }
  }
  return erros;
}

/**
 * Erros depois de uma mudança (D117 item 1): sai o erro do campo que passou a valer; nenhum
 * erro novo entra (isso fica para o próximo envio, como nos campos do `useForm` do Mantine).
 * Devolve o mesmo objeto quando nada muda.
 */
export function revalidarErros(
  schema: SchemaVertical,
  valores: Valores,
  erros: Record<string, string>,
): Record<string, string> {
  const atuais = validar(schema, valores);
  const mantidos = Object.fromEntries(Object.entries(erros).filter(([nome]) => nome in atuais));
  return Object.keys(mantidos).length === Object.keys(erros).length ? erros : mantidos;
}

/**
 * Objeto de parâmetros para a API (D77): só os campos preenchidos e as opções que valem agora,
 * com dinheiro em centavos. O servidor continua validando (D116 item 3).
 */
export function paraParametros(schema: SchemaVertical, valores: Valores): Valores {
  const limpos = sanear(schema, valores);
  const parametros: Valores = {};
  for (const campo of camposDoSchema(schema)) {
    const valor = limpos[campo.nome];
    if (vazio(valor) || campo.tipo === 'desconhecido') continue;
    if (campo.tipo === 'municipios') {
      const municipios = comoMunicipios(valor);
      if (municipios.length > 0) parametros[campo.nome] = municipios;
      continue;
    }
    switch (campo.tipo) {
      case 'dinheiro':
        parametros[campo.nome] = reaisParaCentavos(Number(valor));
        break;
      case 'inteiro':
        parametros[campo.nome] = Math.trunc(Number(valor));
        break;
      case 'numero':
        parametros[campo.nome] = Number(valor);
        break;
      case 'texto':
      case 'municipio':
        parametros[campo.nome] = String(valor).trim();
        break;
      case 'lista_texto': {
        const itens = (valor as unknown[]).map((v) => String(v).trim()).filter((v) => v !== '');
        if (itens.length > 0) parametros[campo.nome] = itens;
        break;
      }
      case 'booleano':
        // Só vai se ligado ou se o schema não tem padrão: falso igual ao padrão é omitido.
        if (valor === true || schema.properties[campo.nome]?.default === undefined) {
          parametros[campo.nome] = Boolean(valor);
        }
        break;
      default:
        parametros[campo.nome] = valor;
    }
  }
  return parametros;
}
