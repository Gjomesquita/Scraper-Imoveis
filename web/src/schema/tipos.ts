// Tipo próprio do schema da vertical (D116 item 5): o OpenAPI tipa `/verticais/{slug}/schema`
// como objeto livre. Cobre só o que o formulário lê: o JSON Schema do Pydantic
// (`model_json_schema()`) mais as dicas `x-ui` (D116 item 2). Chave nova em `x-ui` exige
// decisão nova e suporte aqui (D116 item 6).

export type ValorOpcao = string | number | boolean;

/** Uma escolha oferecida pela interface (D116 item 2, `opcoes`). */
export interface OpcaoUi {
  valor: ValorOpcao;
  rotulo: string;
  /**
   * A opção só vale quando cada propriedade citada tem o valor dado. Ela aparece sempre; marcá-la
   * ajusta as propriedades citadas (D119 item 4).
   */
  so_com?: Record<string, unknown>;
}

export interface DicasUi {
  opcoes?: OpcaoUi[];
  /** Por ora só `centavos`: inteiro em centavos; a interface mostra e recebe reais. */
  unidade?: 'centavos';
  /**
   * Por ora só `municipio`. Com `uf_campo` (apontando a propriedade da UF), escolha de um
   * município dessa UF (D116). Em propriedade `array` de objetos `{uf, nome}`, sem `uf_campo`,
   * escolha múltipla de municípios de qualquer UF (D120 item 6).
   */
  widget?: 'municipio';
  uf_campo?: string;
}

/** Uma propriedade do JSON Schema (o subconjunto que o Pydantic gera para os parâmetros). */
export interface PropriedadeSchema {
  type?: 'string' | 'integer' | 'number' | 'boolean' | 'array' | 'object' | 'null';
  title?: string;
  description?: string;
  enum?: ValorOpcao[];
  anyOf?: PropriedadeSchema[];
  items?: PropriedadeSchema;
  /** Referência a `$defs` (itens de objeto do Pydantic); o formulário não a resolve. */
  $ref?: string;
  minItems?: number;
  minimum?: number;
  maximum?: number;
  minLength?: number;
  default?: unknown;
  'x-ui'?: DicasUi;
}

/** Um município e a sua UF: item do widget `municipio` em lista (D120 itens 1 e 6). */
export interface Municipio {
  uf: string;
  nome: string;
}

export interface SchemaVertical {
  title?: string;
  description?: string;
  type: 'object';
  properties: Record<string, PropriedadeSchema>;
  required?: string[];
  additionalProperties?: boolean;
  /** Modelos aninhados do Pydantic (por exemplo, os itens de `cidades`, D120). */
  $defs?: Record<string, unknown>;
}
