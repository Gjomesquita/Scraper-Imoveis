import { useEffect, useMemo, useState } from 'react';
import {
  ActionIcon,
  Alert,
  Anchor,
  Badge,
  Button,
  Card,
  Group,
  Loader,
  Menu,
  NumberInput,
  Select,
  SimpleGrid,
  Stack,
  Switch,
  Text,
  Title,
} from '@mantine/core';

import {
  listarOfertas,
  marcarExclusao,
  marcarFavorito,
  type Monitoramento,
  type MotivoExclusao,
  type Oferta,
} from '../../api/servicos';
import { useSessao } from '../../auth/sessao';
import { formatarCentavos, formatarDataHora, formatarNumero } from '../../utils/formatters';
import {
  FILTROS_VAZIOS,
  cidadesDaLista,
  comUf,
  filtrarOfertas,
  precoPrincipal,
  rotuloTipo,
  tiposDaLista,
  ufsDaLista,
  type Filtros,
} from './filtros';

// Ofertas do monitoramento (D115 item 1): filtros no front (D115 item 9), favorito e exclusão
// por monitoramento (I9; D113, nota do contrato: o front relê a lista depois de cada marca).
// Sem cor nem filtro de distância (D119 item 1).

/** Rótulos do dicionário de dados (4.5 e 4.7); `venda` aparece como "Compra" (D77). */
const ROTULO_FINALIDADE: Record<string, string> = { venda: 'Compra', aluguel: 'Aluguel' };
const MOTIVOS: { valor: MotivoExclusao; rotulo: string; dica: string }[] = [
  { valor: 'encerrado', rotulo: 'Encerrado', dica: 'saiu do ar; volta sozinho se reaparecer' },
  { valor: 'descartado', rotulo: 'Descartado', dica: 'não me interessa; não volta sozinho' },
];

const reaisParaCent = (v: number | string): number | null =>
  typeof v === 'number' ? Math.round(v * 100) : null;

interface Props {
  monitoramento: Monitoramento;
  aoVoltar: () => void;
}

export function OfertasPage({ monitoramento, aoVoltar }: Props) {
  const { cliente } = useSessao();
  const [ofertas, setOfertas] = useState<Oferta[] | null>(null);
  const [incluirExcluidos, setIncluirExcluidos] = useState(false);
  const [filtros, setFiltros] = useState<Filtros>(FILTROS_VAZIOS);
  const [erro, setErro] = useState<string | null>(null);

  const [versao, setVersao] = useState(0);

  useEffect(() => {
    let cancelado = false;
    listarOfertas(cliente, monitoramento.id, incluirExcluidos)
      .then((lista) => {
        if (!cancelado) setOfertas(lista);
      })
      .catch((e: unknown) => {
        if (cancelado) return;
        setErro(e instanceof Error ? e.message : String(e));
        setOfertas((atual) => atual ?? []);
      });
    return () => {
      cancelado = true;
    };
  }, [cliente, monitoramento.id, incluirExcluidos, versao]);

  const linhas = useMemo(() => filtrarOfertas(ofertas ?? [], filtros), [ofertas, filtros]);

  const marcar = async (acao: () => Promise<unknown>) => {
    try {
      await acao();
      setErro(null);
      setVersao((v) => v + 1);
    } catch (e) {
      setErro(e instanceof Error ? e.message : String(e));
    }
  };

  const mudarFiltro = <K extends keyof Filtros>(chave: K, valor: Filtros[K]) =>
    setFiltros((f) => ({ ...f, [chave]: valor }));

  return (
    <Stack>
      <Group justify="space-between">
        <Title order={2} size="h3">
          {monitoramento.titulo}
        </Title>
        <Button variant="default" onClick={aoVoltar}>
          Voltar
        </Button>
      </Group>

      <Card withBorder radius="md" padding="sm">
        <SimpleGrid cols={{ base: 2, sm: 3 }}>
          <Select
            label="UF"
            data={ufsDaLista(ofertas ?? [])}
            value={filtros.uf}
            onChange={(v) => setFiltros((f) => comUf(f, v))}
            clearable
            placeholder="Todas"
          />
          <Select
            label="Cidade"
            data={cidadesDaLista(ofertas ?? [], filtros.uf)}
            value={filtros.cidade}
            onChange={(v) => mudarFiltro('cidade', v)}
            clearable
            searchable
            placeholder="Todas"
            nothingFoundMessage="Nenhuma cidade"
          />
          <Select
            label="Tipo"
            data={tiposDaLista(ofertas ?? [])}
            value={filtros.tipo}
            onChange={(v) => mudarFiltro('tipo', v)}
            clearable
            placeholder="Todos"
          />
          <NumberInput
            label="Preço mín."
            description="No aluguel, compara o total mensal"
            prefix="R$ "
            decimalSeparator=","
            thousandSeparator="."
            decimalScale={2}
            allowNegative={false}
            hideControls
            value={filtros.precoMinCent === null ? '' : filtros.precoMinCent / 100}
            onChange={(v) => mudarFiltro('precoMinCent', reaisParaCent(v))}
          />
          <NumberInput
            label="Preço máx."
            description="No aluguel, compara o total mensal"
            prefix="R$ "
            decimalSeparator=","
            thousandSeparator="."
            decimalScale={2}
            allowNegative={false}
            hideControls
            value={filtros.precoMaxCent === null ? '' : filtros.precoMaxCent / 100}
            onChange={(v) => mudarFiltro('precoMaxCent', reaisParaCent(v))}
          />
        </SimpleGrid>
        <Switch
          mt="sm"
          label="Mostrar excluídas"
          checked={incluirExcluidos}
          onChange={(e) => setIncluirExcluidos(e.currentTarget.checked)}
        />
      </Card>

      {erro && (
        <Alert color="red" withCloseButton onClose={() => setErro(null)}>
          {erro}
        </Alert>
      )}
      {ofertas === null && <Loader aria-label="Carregando ofertas" />}
      {ofertas !== null && (
        <Text size="sm" c="dimmed">
          {linhas.length} de {ofertas.length} ofertas
        </Text>
      )}

      {linhas.map((oferta) => (
        <CartaoOferta
          key={oferta.anuncio_id}
          oferta={oferta}
          aoFavoritar={(favorito) =>
            marcar(() => marcarFavorito(cliente, monitoramento.id, oferta.anuncio_id, favorito))
          }
          aoExcluir={(excluido, motivo) =>
            marcar(() =>
              marcarExclusao(cliente, monitoramento.id, oferta.anuncio_id, excluido, motivo),
            )
          }
        />
      ))}
    </Stack>
  );
}

interface CartaoProps {
  oferta: Oferta;
  aoFavoritar: (favorito: boolean) => void;
  aoExcluir: (excluido: boolean, motivo?: MotivoExclusao) => void;
}

function CartaoOferta({ oferta: o, aoFavoritar, aoExcluir }: CartaoProps) {
  const finalidade = o.finalidade ? (ROTULO_FINALIDADE[o.finalidade] ?? o.finalidade) : null;
  const atributos = [
    o.tipo_imovel && rotuloTipo(o.tipo_imovel),
    o.area_m2 !== null && `${formatarNumero(o.area_m2)} m²`,
    o.quartos !== null && `${o.quartos} quartos`,
    o.banheiros !== null && `${o.banheiros} banheiros`,
    o.vagas !== null && `${o.vagas} vagas`,
  ].filter(Boolean);
  const local = [o.bairro, o.cidade, o.uf].filter(Boolean).join(', ');

  return (
    <Card
      withBorder
      radius="md"
      padding="sm"
      style={{ opacity: o.excluido ? 0.6 : 1 }}
    >
      <Group justify="space-between" align="flex-start" wrap="nowrap">
        <Stack gap={4} style={{ minWidth: 0 }}>
          <Anchor href={o.link} target="_blank" rel="noopener noreferrer" fw={600}>
            {o.titulo}
          </Anchor>
          <Group gap="xs">
            {finalidade && <Badge variant="light">{finalidade}</Badge>}
            <Text fw={700}>{formatarCentavos(precoPrincipal(o))}</Text>
            {o.finalidade === 'aluguel' && o.total_mensal_cent !== null && (
              <Text size="sm">
                Total mensal {formatarCentavos(o.total_mensal_cent)}
                {o.total_completo === false && ' (incompleto)'}
              </Text>
            )}
          </Group>
          <Text size="sm" c="dimmed">
            Condomínio {formatarCentavos(o.condominio_cent)} · IPTU {formatarCentavos(o.iptu_cent)}
          </Text>
          {atributos.length > 0 && <Text size="sm">{atributos.join(' · ')}</Text>}
          {local && <Text size="sm">{local}</Text>}
          <Text size="xs" c="dimmed">
            Vista pela primeira vez {formatarDataHora(o.primeira_vez)} · por último{' '}
            {formatarDataHora(o.ultima_vez)}
            {o.excluido && o.motivo_exclusao && ` · Excluída (${o.motivo_exclusao})`}
          </Text>
        </Stack>
        <Group gap={4} wrap="nowrap">
          <ActionIcon
            variant={o.favorito ? 'filled' : 'subtle'}
            color="yellow"
            aria-label={o.favorito ? 'Tirar dos favoritos' : 'Marcar como favorito'}
            aria-pressed={o.favorito}
            onClick={() => aoFavoritar(!o.favorito)}
          >
            {o.favorito ? '★' : '☆'}
          </ActionIcon>
          {o.excluido ? (
            <Button size="compact-xs" variant="subtle" onClick={() => aoExcluir(false)}>
              Desfazer exclusão
            </Button>
          ) : (
            <Menu position="bottom-end" withinPortal>
              <Menu.Target>
                <Button size="compact-xs" variant="subtle" color="red">
                  Excluir
                </Button>
              </Menu.Target>
              <Menu.Dropdown>
                {MOTIVOS.map((m) => (
                  <Menu.Item key={m.valor} onClick={() => aoExcluir(true, m.valor)}>
                    {m.rotulo}
                    <Text size="xs" c="dimmed">
                      {m.dica}
                    </Text>
                  </Menu.Item>
                ))}
              </Menu.Dropdown>
            </Menu>
          )}
        </Group>
      </Group>
    </Card>
  );
}
