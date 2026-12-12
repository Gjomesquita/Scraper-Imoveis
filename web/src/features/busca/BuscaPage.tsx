import { useEffect, useMemo, useState } from 'react';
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
  Table,
  Text,
  Title,
} from '@mantine/core';

import {
  buscar,
  listarVerticais,
  obterSchema,
  type BuscaSaida,
  type Vertical,
} from '../../api/servicos';
import { useSessao } from '../../auth/sessao';
import { buscarMunicipio } from '../../geo/proximidade';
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
import { CartaoOferta } from '../ofertas/CartaoOferta';
import {
  comDistancia,
  FILTROS_VAZIOS,
  filtrarOfertas,
  LIMITE_DISTANCIA_KM,
  ufsDaLista,
  type Filtros,
} from '../ofertas/filtros';
import { FiltrosOfertas } from '../ofertas/FiltrosOfertas';
import { mensagemDeErroDaBusca } from './erros';
import { itemParaOferta } from './item';

// Busca avulsa (D118): o formulário gerado do schema (D116), cidade de referência opcional e o
// resultado na apresentação da lista de ofertas, sem favorito nem exclusão (item 2). Mostra o
// desfecho de cada fonte (item 3) e bloqueia novo envio enquanto busca (item 4).

export function BuscaPage() {
  const { cliente } = useSessao();
  const { municipios, indice } = useMunicipios();
  const [verticais, setVerticais] = useState<Vertical[] | null>(null);
  const [vertical, setVertical] = useState<string | null>(null);
  const [schema, setSchema] = useState<SchemaVertical | null>(null);
  const [parametros, setParametros] = useState<Valores>({});
  const [erros, setErros] = useState<Record<string, string>>({});
  const [referencia, setReferencia] = useState<MunicipioEscolhido | null>(null);
  const [erro, setErro] = useState<string | null>(null);
  const [buscando, setBuscando] = useState(false);
  const [resultado, setResultado] = useState<BuscaSaida | null>(null);
  const [referenciaDoResultado, setReferenciaDoResultado] = useState<MunicipioEscolhido | null>(
    null,
  );
  const [filtros, setFiltros] = useState<Filtros>(FILTROS_VAZIOS);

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
        setErros({});
      })
      .catch((e: unknown) => {
        if (!cancelado) setErro(e instanceof Error ? e.message : String(e));
      });
    return () => {
      cancelado = true;
    };
  }, [cliente, vertical]);

  const mudarParametros = (novos: Valores) => {
    setParametros(novos);
    if (schema) setErros((atuais) => revalidarErros(schema, novos, atuais));
  };

  const enviar = async (evento: React.FormEvent) => {
    evento.preventDefault();
    if (buscando || !vertical || !schema) return;
    const encontrados = validar(schema, parametros);
    setErros(encontrados);
    if (Object.keys(encontrados).length > 0) return;

    setBuscando(true);
    setErro(null);
    try {
      const saida = await buscar(cliente, {
        vertical,
        parametros: paraParametros(schema, parametros),
      });
      setResultado(saida);
      setReferenciaDoResultado(referencia);
      setFiltros(FILTROS_VAZIOS);
    } catch (e) {
      setErro(mensagemDeErroDaBusca(e));
    } finally {
      setBuscando(false);
    }
  };

  const ofertas = useMemo(
    () => (resultado?.itens ?? []).map((item, i) => itemParaOferta(item, i)),
    [resultado],
  );
  const municipioRef = useMemo(
    () =>
      buscarMunicipio(
        indice,
        referenciaDoResultado?.nome ?? null,
        referenciaDoResultado?.uf ?? null,
      ),
    [indice, referenciaDoResultado],
  );
  const linhas = useMemo(
    () => filtrarOfertas(comDistancia(ofertas, municipioRef, indice), filtros),
    [ofertas, municipioRef, indice, filtros],
  );

  return (
    <Stack>
      <Paper withBorder p="lg" radius="md">
        <form onSubmit={(e) => void enviar(e)} noValidate>
          <Stack>
            <Title order={2} size="h3">
              Busca avulsa
            </Title>
            <Text size="sm" c="dimmed">
              Consulta as fontes agora, sem gravar nada. Cada busca faz requisições reais à fonte.
            </Text>
            <SimpleGrid cols={{ base: 1, sm: 2 }}>
              {verticais && verticais.length > 1 && (
                <Select
                  label="Assunto"
                  data={verticais.map((v) => ({
                    value: v.slug,
                    label: v.nome,
                  }))}
                  value={vertical}
                  onChange={setVertical}
                  allowDeselect={false}
                />
              )}
              <SeletorMunicipio
                rotulo="Cidade de referência"
                descricao="Opcional: para a distância de cada oferta (verde perto, vermelho longe)."
                municipios={municipios}
                valor={referencia}
                onChange={setReferencia}
              />
            </SimpleGrid>

            <Divider label={schema?.title ?? 'Parâmetros da busca'} labelPosition="left" />
            {schema ? (
              <SchemaForm
                schema={schema}
                valores={parametros}
                onChange={mudarParametros}
                erros={erros}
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
              <Button type="submit" loading={buscando} disabled={!schema || buscando}>
                Buscar
              </Button>
              {buscando && (
                <Text size="sm" c="dimmed">
                  Buscando nas fontes; pode levar alguns segundos...
                </Text>
              )}
            </Group>
          </Stack>
        </form>
      </Paper>

      {resultado && (
        <>
          <Title order={3} size="h4">
            Resultado
          </Title>
          <Table withTableBorder aria-label="Desfecho por fonte">
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Fonte</Table.Th>
                <Table.Th>Desfecho</Table.Th>
                <Table.Th>Motivo da parada</Table.Th>
                <Table.Th>Itens</Table.Th>
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {resultado.fontes.map((f) => (
                <Table.Tr key={f.fonte}>
                  <Table.Td>{f.fonte}</Table.Td>
                  <Table.Td>{f.outcome}</Table.Td>
                  <Table.Td>{f.stop_reason}</Table.Td>
                  <Table.Td>{f.itens}</Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
          <Text size="sm" c="dimmed">
            {referenciaDoResultado
              ? `Distância até ${referenciaDoResultado.nome} - ${referenciaDoResultado.uf}: verde perto, vermelho a partir de ${LIMITE_DISTANCIA_KM} km.`
              : 'Sem cidade de referência: as ofertas ficam sem distância.'}
          </Text>
          <FiltrosOfertas
            filtros={filtros}
            onChange={setFiltros}
            ufs={ufsDaLista(ofertas)}
            comReferencia={!!municipioRef}
          />
          <Text size="sm" c="dimmed">
            {linhas.length} de {ofertas.length} ofertas
          </Text>
          {linhas.map((linha) => (
            <CartaoOferta key={linha.oferta.anuncio_id} linha={linha} />
          ))}
        </>
      )}
    </Stack>
  );
}
