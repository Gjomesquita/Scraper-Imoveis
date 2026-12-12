import {
  ActionIcon,
  Anchor,
  Badge,
  Box,
  Button,
  Card,
  Group,
  Menu,
  Stack,
  Text,
} from '@mantine/core';

import type { MotivoExclusao } from '../../api/servicos';
import { formatarCentavos, formatarDataHora, formatarNumero } from '../../utils/formatters';
import { precoPrincipal, type OfertaComDistancia } from './filtros';

// Cartão de uma oferta (D115 item 1), usado na lista do monitoramento e no resultado da busca
// avulsa (D118 item 1). Sem `acoes`, não há favorito nem exclusão (D118 item 2); sem
// `primeira_vez`, as datas não aparecem (a busca avulsa não grava nada).

/** Rótulos do dicionário de dados (4.5 e 4.7); `venda` aparece como "Compra" (D77). */
const ROTULO_FINALIDADE: Record<string, string> = {
  venda: 'Compra',
  aluguel: 'Aluguel',
};
const MOTIVOS: { valor: MotivoExclusao; rotulo: string; dica: string }[] = [
  {
    valor: 'encerrado',
    rotulo: 'Encerrado',
    dica: 'saiu do ar; volta sozinho se reaparecer',
  },
  {
    valor: 'descartado',
    rotulo: 'Descartado',
    dica: 'não me interessa; não volta sozinho',
  },
];

const capitalizar = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

export interface AcoesOferta {
  aoFavoritar: (favorito: boolean) => void;
  aoExcluir: (excluido: boolean, motivo?: MotivoExclusao) => void;
}

interface CartaoProps {
  linha: OfertaComDistancia;
  acoes?: AcoesOferta;
}

export function CartaoOferta({ linha, acoes }: CartaoProps) {
  const { oferta: o, proximidade } = linha;
  const finalidade = o.finalidade ? (ROTULO_FINALIDADE[o.finalidade] ?? o.finalidade) : null;
  const atributos = [
    o.tipo_imovel && capitalizar(o.tipo_imovel),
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
      style={{
        borderLeft: `6px solid ${proximidade?.cor ?? 'var(--mantine-color-gray-3)'}`,
        opacity: o.excluido ? 0.6 : 1,
      }}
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
          <Group gap="xs">
            {local && <Text size="sm">{local}</Text>}
            {proximidade && (
              <Box
                component="span"
                fz="sm"
                fw={700}
                style={{ color: proximidade.corTexto }}
                aria-label={`Distância: ${proximidade.rotulo}`}
              >
                {proximidade.rotulo}
              </Box>
            )}
          </Group>
          {o.primeira_vez && (
            <Text size="xs" c="dimmed">
              Vista pela primeira vez {formatarDataHora(o.primeira_vez)} · por último{' '}
              {formatarDataHora(o.ultima_vez)}
              {o.excluido && o.motivo_exclusao && ` · Excluída (${o.motivo_exclusao})`}
            </Text>
          )}
        </Stack>
        {acoes && (
          <Group gap={4} wrap="nowrap">
            <ActionIcon
              variant={o.favorito ? 'filled' : 'subtle'}
              color="yellow"
              aria-label={o.favorito ? 'Tirar dos favoritos' : 'Marcar como favorito'}
              aria-pressed={o.favorito}
              onClick={() => acoes.aoFavoritar(!o.favorito)}
            >
              {o.favorito ? '★' : '☆'}
            </ActionIcon>
            {o.excluido ? (
              <Button size="compact-xs" variant="subtle" onClick={() => acoes.aoExcluir(false)}>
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
                    <Menu.Item key={m.valor} onClick={() => acoes.aoExcluir(true, m.valor)}>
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
        )}
      </Group>
    </Card>
  );
}
