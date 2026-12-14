import {
  Checkbox,
  Group,
  MultiSelect,
  NumberInput,
  Radio,
  Select,
  SimpleGrid,
  Switch,
  TagsInput,
  Text,
  TextInput,
} from '@mantine/core';

import type { LinhaMunicipio } from '../geo/useMunicipios';
import {
  aplicarMudanca,
  camposDoSchema,
  comoMunicipios,
  opcoesDoCampo,
  type Campo,
  type Valores,
} from './campos';
import type { SchemaVertical, ValorOpcao } from './tipos';
import { SeletorMunicipio, SeletorMunicipios } from './widgets/SeletorMunicipio';

// Formulário gerado do schema da vertical (D2, D116): o front não conhece imóveis; escolhe o
// campo pelas dicas `x-ui` e, na falta delas, pelo tipo do JSON Schema. Componente controlado:
// os valores ficam com quem o usa (MonitoramentoForm), na forma da interface (reais). Todas as
// opções aparecem sempre; marcar uma cujo `so_com` não vale ajusta as propriedades citadas
// (`aplicarMudanca`, D119 item 4).

/** Até este número de opções, botões de rádio ou caixas de seleção; acima, lista suspensa. */
const MAX_OPCOES_VISIVEIS = 8;

interface Props {
  schema: SchemaVertical;
  valores: Valores;
  onChange: (valores: Valores) => void;
  erros?: Record<string, string>;
  /** Tabela de municípios para o widget `municipio` (null enquanto carrega). */
  municipios: readonly LinhaMunicipio[] | null;
}

const numeroOuVazio = (v: unknown): number | string =>
  typeof v === 'number' || typeof v === 'string' ? v : '';

export function SchemaForm({ schema, valores, onChange, erros = {}, municipios }: Props) {
  const mudar = (nome: string, valor: unknown) =>
    onChange(aplicarMudanca(schema, valores, nome, valor));

  return (
    <SimpleGrid cols={{ base: 1, sm: 2 }} spacing="md">
      {camposDoSchema(schema).map((campo) => (
        <CampoSchema
          key={campo.nome}
          campo={campo}
          valores={valores}
          erro={erros[campo.nome]}
          municipios={municipios}
          mudar={(valor) => mudar(campo.nome, valor)}
        />
      ))}
    </SimpleGrid>
  );
}

interface CampoProps {
  campo: Campo;
  valores: Valores;
  erro: string | undefined;
  municipios: readonly LinhaMunicipio[] | null;
  mudar: (valor: unknown) => void;
}

function CampoSchema({ campo, valores, erro, municipios, mudar }: CampoProps) {
  const valor = valores[campo.nome];
  const comum = {
    label: campo.rotulo,
    description: campo.base.description,
    error: erro,
    withAsterisk: campo.obrigatorio,
  };

  switch (campo.tipo) {
    case 'escolha': {
      const opcoes = opcoesDoCampo(campo);
      const deTexto = (s: string | null): ValorOpcao | null =>
        opcoes.find((o) => String(o.valor) === s)?.valor ?? null;
      const atual = valor === null || valor === undefined ? null : String(valor);
      if (opcoes.length <= MAX_OPCOES_VISIVEIS) {
        return (
          <Radio.Group {...comum} value={atual} onChange={(s) => mudar(deTexto(s))}>
            <Group mt="xs">
              {opcoes.map((o) => (
                <Radio key={String(o.valor)} value={String(o.valor)} label={o.rotulo} />
              ))}
            </Group>
          </Radio.Group>
        );
      }
      return (
        <Select
          {...comum}
          data={opcoes.map((o) => ({ value: String(o.valor), label: o.rotulo }))}
          value={atual}
          onChange={(s) => mudar(deTexto(s))}
          searchable
          // Sem isto, digitar desmarca a opção ativa e o Enter não escolhe nada (D117 item 1).
          selectFirstOptionOnChange
          clearable={!campo.obrigatorio}
          nothingFoundMessage="Nada encontrado"
        />
      );
    }

    case 'escolha_multipla': {
      const opcoes = opcoesDoCampo(campo);
      const atuais = (Array.isArray(valor) ? valor : []).map(String);
      const deTextos = (ss: string[]): ValorOpcao[] =>
        opcoes.filter((o) => ss.includes(String(o.valor))).map((o) => o.valor);
      if (opcoes.length <= MAX_OPCOES_VISIVEIS) {
        return (
          <Checkbox.Group {...comum} value={atuais} onChange={(ss) => mudar(deTextos(ss))}>
            <Group mt="xs">
              {opcoes.map((o) => (
                <Checkbox key={String(o.valor)} value={String(o.valor)} label={o.rotulo} />
              ))}
            </Group>
          </Checkbox.Group>
        );
      }
      return (
        <MultiSelect
          {...comum}
          data={opcoes.map((o) => ({ value: String(o.valor), label: o.rotulo }))}
          value={atuais}
          onChange={(ss) => mudar(deTextos(ss))}
          searchable
          clearable
        />
      );
    }

    case 'municipios':
      // D120 item 6: municípios de qualquer UF; a UF é um auxiliar do próprio widget.
      return (
        <SeletorMunicipios
          rotulo={campo.rotulo}
          descricao={campo.base.description}
          erro={erro}
          obrigatorio={campo.obrigatorio}
          municipios={municipios}
          valor={comoMunicipios(valor)}
          onChange={mudar}
        />
      );

    case 'municipio': {
      // D116: um município da UF de `uf_campo`.
      const ufCampo = campo.dicas.uf_campo;
      const daUf = ufCampo ? valores[ufCampo] : null;
      return (
        <SeletorMunicipio
          rotulo={campo.rotulo}
          descricao={campo.base.description}
          erro={erro}
          obrigatorio={campo.obrigatorio}
          municipios={municipios}
          uf={typeof daUf === 'string' && daUf ? daUf : null}
          valor={typeof valor === 'string' && valor ? valor : null}
          onChange={mudar}
        />
      );
    }

    case 'dinheiro':
      return (
        <NumberInput
          {...comum}
          value={numeroOuVazio(valor)}
          onChange={mudar}
          prefix="R$ "
          decimalSeparator=","
          thousandSeparator="."
          decimalScale={2}
          min={campo.base.minimum !== undefined ? campo.base.minimum / 100 : undefined}
          allowNegative={false}
          hideControls
        />
      );

    case 'inteiro':
    case 'numero':
      return (
        <NumberInput
          {...comum}
          value={numeroOuVazio(valor)}
          onChange={mudar}
          allowDecimal={campo.tipo === 'numero'}
          decimalSeparator=","
          min={campo.base.minimum}
          max={campo.base.maximum}
          allowNegative={campo.base.minimum === undefined || campo.base.minimum < 0}
        />
      );

    case 'lista_texto':
      return (
        <TagsInput
          {...comum}
          value={Array.isArray(valor) ? valor.map(String) : []}
          onChange={mudar}
          placeholder="Digite e tecle Enter"
          clearable
        />
      );

    case 'texto':
      return (
        <TextInput
          {...comum}
          value={typeof valor === 'string' ? valor : ''}
          onChange={(e) => mudar(e.currentTarget.value)}
        />
      );

    case 'booleano':
      return (
        <Switch
          label={campo.rotulo}
          description={campo.base.description}
          error={erro}
          checked={valor === true}
          onChange={(e) => mudar(e.currentTarget.checked)}
          mt="lg"
        />
      );

    default:
      return (
        <Text size="sm" c="dimmed">
          {campo.rotulo}: tipo de campo sem suporte no formulário.
        </Text>
      );
  }
}
