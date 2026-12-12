import { useEffect, useState } from 'react';
import {
  Alert,
  Button,
  Divider,
  Group,
  Loader,
  Paper,
  Select,
  SimpleGrid,
  Stack,
  Switch,
  Text,
  TextInput,
  Title,
} from '@mantine/core';
import { useForm } from '@mantine/form';

import {
  criarMonitoramento,
  listarVerticais,
  obterSchema,
  type NovoMonitoramento,
  type Vertical,
} from '../../api/servicos';
import { useSessao } from '../../auth/sessao';
import { useMunicipios } from '../../geo/useMunicipios';
import {
  paraParametros,
  revalidarErros,
  validar,
  valoresIniciais,
  type Valores,
} from '../../schema/campos';
import { SchemaForm } from '../../schema/SchemaForm';
import type { SchemaVertical } from '../../schema/tipos';
import { SeletorMunicipio, type MunicipioEscolhido } from '../../schema/widgets/SeletorMunicipio';
import { FREQUENCIA_DIARIA, FREQUENCIAS, horaLocalParaUtcMin, horaParaMinutos } from './agenda';

// Criação de monitoramento (D115 item 1). Esqueleto do `MonitoramentoForm` do Busca-rodas
// (título, frequência, hora da diária, notificar, cidade de referência); os parâmetros vêm do
// schema da vertical (SchemaForm, D116). Fontes vazias = todas as da vertical (I10).

interface Props {
  aoSalvar: () => void;
  aoCancelar: () => void;
}

interface CamposGerais {
  titulo: string;
  frequencia: string;
  hora: string;
  notificar: boolean;
  referencia: MunicipioEscolhido | null;
}

export function MonitoramentoForm({ aoSalvar, aoCancelar }: Props) {
  const { cliente } = useSessao();
  const { municipios } = useMunicipios();
  const [verticais, setVerticais] = useState<Vertical[] | null>(null);
  const [vertical, setVertical] = useState<string | null>(null);
  const [schema, setSchema] = useState<SchemaVertical | null>(null);
  const [parametros, setParametros] = useState<Valores>({});
  const [errosParametros, setErrosParametros] = useState<Record<string, string>>({});
  const [erro, setErro] = useState<string | null>(null);
  const [salvando, setSalvando] = useState(false);

  const form = useForm<CamposGerais>({
    mode: 'controlled',
    initialValues: {
      titulo: '',
      frequencia: '360',
      hora: '08:00',
      notificar: true,
      referencia: null,
    },
    validate: {
      titulo: (v) => (v.trim() ? null : 'Informe um título'),
      hora: (v, valores) =>
        Number(valores.frequencia) === FREQUENCIA_DIARIA && horaParaMinutos(v) === null
          ? 'Hora inválida'
          : null,
    },
  });

  useEffect(() => {
    let cancelado = false;
    listarVerticais(cliente)
      .then((lista) => {
        if (cancelado) return;
        setVerticais(lista);
        if (lista.length === 1 && lista[0]) setVertical(lista[0].slug);
      })
      .catch((e: unknown) => {
        if (!cancelado) setErro(e instanceof Error ? e.message : String(e));
      });
    return () => {
      cancelado = true;
    };
  }, [cliente]);

  useEffect(() => {
    if (!vertical) return;
    let cancelado = false;
    obterSchema(cliente, vertical)
      .then((s) => {
        if (cancelado) return;
        setSchema(s);
        setParametros(valoresIniciais(s));
        setErrosParametros({});
      })
      .catch((e: unknown) => {
        if (!cancelado) setErro(e instanceof Error ? e.message : String(e));
      });
    return () => {
      cancelado = true;
    };
  }, [cliente, vertical]);

  /** Confere os obrigatórios do schema; roda também quando os campos gerais têm erro. */
  const parametrosValidos = (): boolean => {
    if (!schema) return false;
    const erros = validar(schema, parametros);
    setErrosParametros(erros);
    return Object.keys(erros).length === 0;
  };

  /** Guarda os parâmetros e tira o aviso dos campos que passaram a valer (D117 item 1). */
  const mudarParametros = (novos: Valores) => {
    setParametros(novos);
    if (schema) setErrosParametros((erros) => revalidarErros(schema, novos, erros));
  };

  const salvar = form.onSubmit(async (campos) => {
    if (!vertical || !schema || !parametrosValidos()) return;

    const frequencia = Number(campos.frequencia);
    const novo: NovoMonitoramento = {
      vertical,
      titulo: campos.titulo.trim(),
      frequencia_min: frequencia,
      hora_diario_min: frequencia === FREQUENCIA_DIARIA ? horaLocalParaUtcMin(campos.hora) : null,
      notificar: campos.notificar,
      parametros: paraParametros(schema, parametros),
      referencia_cidade: campos.referencia?.nome ?? null,
      referencia_uf: campos.referencia?.uf ?? null,
    };
    setSalvando(true);
    setErro(null);
    try {
      await criarMonitoramento(cliente, novo);
      aoSalvar();
    } catch (e) {
      setErro(e instanceof Error ? e.message : String(e));
      setSalvando(false);
    }
  }, parametrosValidos);

  const diaria = Number(form.getValues().frequencia) === FREQUENCIA_DIARIA;

  return (
    <Paper withBorder p="lg" radius="md">
      <form onSubmit={salvar} noValidate>
        <Stack>
          <Title order={2} size="h3">
            Novo monitoramento
          </Title>

          <SimpleGrid cols={{ base: 1, sm: 2 }}>
            <TextInput
              label="Título"
              withAsterisk
              placeholder="Ex.: Apartamento para alugar perto do trabalho"
              key={form.key('titulo')}
              {...form.getInputProps('titulo')}
            />
            {verticais && verticais.length > 1 && (
              <Select
                label="Assunto"
                data={verticais.map((v) => ({ value: v.slug, label: v.nome }))}
                value={vertical}
                onChange={setVertical}
                allowDeselect={false}
              />
            )}
            <Select
              label="Frequência"
              data={FREQUENCIAS.map((f) => ({ value: String(f.minutos), label: f.rotulo }))}
              allowDeselect={false}
              key={form.key('frequencia')}
              {...form.getInputProps('frequencia')}
            />
            {diaria && (
              <TextInput
                type="time"
                label="Hora (horário local)"
                description="Gravada em UTC no servidor."
                key={form.key('hora')}
                {...form.getInputProps('hora')}
              />
            )}
            <SeletorMunicipio
              rotulo="Cidade de referência"
              descricao="Para a distância de cada oferta (verde perto, vermelho longe)."
              municipios={municipios}
              valor={form.getValues().referencia}
              onChange={(m) => form.setFieldValue('referencia', m)}
            />
            <Switch
              label="Notificar novidades"
              mt="lg"
              key={form.key('notificar')}
              {...form.getInputProps('notificar', { type: 'checkbox' })}
            />
          </SimpleGrid>

          <Divider label={schema?.title ?? 'Parâmetros da busca'} labelPosition="left" />
          {schema ? (
            <SchemaForm
              schema={schema}
              valores={parametros}
              onChange={mudarParametros}
              erros={errosParametros}
              municipios={municipios}
            />
          ) : erro ? null : (
            <Group gap="xs">
              <Loader size="sm" />
              <Text size="sm" c="dimmed">
                Carregando o formulário da busca...
              </Text>
            </Group>
          )}

          {erro && (
            <Alert color="red" title="Erro">
              {erro}
            </Alert>
          )}
          <Group>
            <Button type="submit" loading={salvando} disabled={!schema}>
              Criar monitoramento
            </Button>
            <Button variant="default" onClick={aoCancelar} disabled={salvando}>
              Cancelar
            </Button>
          </Group>
        </Stack>
      </form>
    </Paper>
  );
}
