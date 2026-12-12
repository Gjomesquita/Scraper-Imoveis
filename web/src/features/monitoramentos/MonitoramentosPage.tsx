import { useEffect, useState } from 'react';
import {
  Alert,
  Badge,
  Button,
  Card,
  Group,
  Loader,
  Modal,
  Stack,
  Switch,
  Text,
  Title,
} from '@mantine/core';

import {
  alterarMonitoramento,
  excluirMonitoramento,
  executarMonitoramento,
  listarMonitoramentos,
  type EstadoMonitoramento,
  type Monitoramento,
} from '../../api/servicos';
import { useSessao } from '../../auth/sessao';
import { formatarDataHora } from '../../utils/formatters';
import { rotuloFrequencia } from './agenda';

// Lista de monitoramentos com pausar, arquivar, excluir e "executar agora" (D115 item 1).
// Execução manual: 202 aceita e roda em segundo plano; 409 e 503 mostram o `detail` (D111 item 3).

const ROTULO_ESTADO: Record<EstadoMonitoramento, string> = {
  ativo: 'Ativo',
  pausado: 'Pausado',
  arquivado: 'Arquivado',
};
const COR_ESTADO: Record<EstadoMonitoramento, string> = {
  ativo: 'green',
  pausado: 'yellow',
  arquivado: 'gray',
};

interface Props {
  aoCriar: () => void;
  aoVerOfertas: (monitoramento: Monitoramento) => void;
}

interface Aviso {
  cor: 'green' | 'red';
  texto: string;
}

export function MonitoramentosPage({ aoCriar, aoVerOfertas }: Props) {
  const { cliente } = useSessao();
  const [lista, setLista] = useState<Monitoramento[] | null>(null);
  const [mostrarArquivados, setMostrarArquivados] = useState(false);
  const [aviso, setAviso] = useState<Aviso | null>(null);
  const [ocupado, setOcupado] = useState<number | null>(null);
  const [aExcluir, setAExcluir] = useState<Monitoramento | null>(null);

  const [versao, setVersao] = useState(0);
  const recarregar = () => setVersao((v) => v + 1);

  useEffect(() => {
    let cancelado = false;
    listarMonitoramentos(cliente)
      .then((l) => {
        if (!cancelado) setLista(l);
      })
      .catch((e: unknown) => {
        if (cancelado) return;
        setAviso({ cor: 'red', texto: e instanceof Error ? e.message : String(e) });
        setLista((atual) => atual ?? []);
      });
    return () => {
      cancelado = true;
    };
  }, [cliente, versao]);

  const agir = async (mon: Monitoramento, acao: () => Promise<unknown>, sucesso?: string) => {
    setOcupado(mon.id);
    setAviso(null);
    try {
      await acao();
      if (sucesso) setAviso({ cor: 'green', texto: sucesso });
      recarregar();
    } catch (e) {
      setAviso({ cor: 'red', texto: e instanceof Error ? e.message : String(e) });
    } finally {
      setOcupado(null);
    }
  };

  const mudarEstado = (mon: Monitoramento, estado: EstadoMonitoramento) =>
    agir(mon, () => alterarMonitoramento(cliente, mon.id, { estado }));

  const visiveis = (lista ?? []).filter((m) => mostrarArquivados || m.estado !== 'arquivado');

  return (
    <Stack>
      <Group justify="space-between">
        <Title order={2} size="h3">
          Monitoramentos
        </Title>
        <Button onClick={aoCriar}>Novo monitoramento</Button>
      </Group>
      <Switch
        label="Mostrar arquivados"
        checked={mostrarArquivados}
        onChange={(e) => setMostrarArquivados(e.currentTarget.checked)}
      />
      {aviso && (
        <Alert color={aviso.cor} withCloseButton onClose={() => setAviso(null)}>
          {aviso.texto}
        </Alert>
      )}
      {lista === null && <Loader aria-label="Carregando monitoramentos" />}
      {lista !== null && visiveis.length === 0 && (
        <Text c="dimmed">Nenhum monitoramento. Crie o primeiro em "Novo monitoramento".</Text>
      )}

      {visiveis.map((mon) => {
        const carregando = ocupado === mon.id;
        return (
          <Card key={mon.id} withBorder radius="md" padding="md">
            <Group justify="space-between" align="flex-start" wrap="nowrap">
              <Stack gap={4}>
                <Group gap="xs">
                  <Text fw={600}>{mon.titulo}</Text>
                  <Badge color={COR_ESTADO[mon.estado]} variant="light">
                    {ROTULO_ESTADO[mon.estado]}
                  </Badge>
                </Group>
                <Text size="sm" c="dimmed">
                  {rotuloFrequencia(mon.frequencia_min, mon.hora_diario_min)}
                  {mon.referencia_cidade &&
                    ` · Referência: ${mon.referencia_cidade} - ${mon.referencia_uf ?? ''}`}
                </Text>
                <Text size="sm" c="dimmed">
                  Última execução: {formatarDataHora(mon.ultima_execucao_em)}
                </Text>
                {mon.ultima_falha_msg && (
                  <Text size="sm" c="red">
                    Última falha ({formatarDataHora(mon.ultima_falha_em)}): {mon.ultima_falha_msg}
                  </Text>
                )}
              </Stack>
            </Group>
            <Group gap="xs" mt="sm">
              <Button size="xs" onClick={() => aoVerOfertas(mon)}>
                Ver ofertas
              </Button>
              <Button
                size="xs"
                variant="light"
                loading={carregando}
                disabled={mon.estado === 'arquivado'}
                onClick={() =>
                  agir(
                    mon,
                    () => executarMonitoramento(cliente, mon.id),
                    `Execução de "${mon.titulo}" iniciada; as ofertas aparecem quando ela terminar.`,
                  )
                }
              >
                Executar agora
              </Button>
              {mon.estado === 'ativo' && (
                <Button size="xs" variant="default" disabled={carregando} onClick={() => mudarEstado(mon, 'pausado')}>
                  Pausar
                </Button>
              )}
              {mon.estado === 'pausado' && (
                <Button size="xs" variant="default" disabled={carregando} onClick={() => mudarEstado(mon, 'ativo')}>
                  Retomar
                </Button>
              )}
              {mon.estado !== 'arquivado' ? (
                <Button size="xs" variant="default" disabled={carregando} onClick={() => mudarEstado(mon, 'arquivado')}>
                  Arquivar
                </Button>
              ) : (
                <Button size="xs" variant="default" disabled={carregando} onClick={() => mudarEstado(mon, 'ativo')}>
                  Desarquivar
                </Button>
              )}
              <Button size="xs" color="red" variant="subtle" disabled={carregando} onClick={() => setAExcluir(mon)}>
                Excluir
              </Button>
            </Group>
          </Card>
        );
      })}

      <Modal opened={aExcluir !== null} onClose={() => setAExcluir(null)} title="Excluir monitoramento">
        <Text>
          Excluir "{aExcluir?.titulo}" apaga também as verificações, a lista de ofertas, os
          favoritos, as exclusões e os eventos dele. Não dá para desfazer. Para só parar, use Arquivar.
        </Text>
        <Group justify="flex-end" mt="md">
          <Button variant="default" onClick={() => setAExcluir(null)}>
            Cancelar
          </Button>
          <Button
            color="red"
            onClick={() => {
              const mon = aExcluir;
              setAExcluir(null);
              if (mon) void agir(mon, () => excluirMonitoramento(cliente, mon.id), `"${mon.titulo}" excluído.`);
            }}
          >
            Excluir
          </Button>
        </Group>
      </Modal>
    </Stack>
  );
}
