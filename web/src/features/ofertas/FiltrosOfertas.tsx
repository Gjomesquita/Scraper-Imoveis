import type { ReactNode } from 'react';
import { Card, NumberInput, Select, SimpleGrid } from '@mantine/core';

import type { Filtros } from './filtros';

// Filtros da lista de ofertas (D115 item 9, D117 item 2), na lista do monitoramento e no
// resultado da busca avulsa (D118 item 1).

const reaisParaCent = (v: number | string): number | null =>
  typeof v === 'number' ? Math.round(v * 100) : null;

interface Props {
  filtros: Filtros;
  onChange: (filtros: Filtros) => void;
  ufs: string[];
  comReferencia: boolean;
  children?: ReactNode;
}

export function FiltrosOfertas({ filtros, onChange, ufs, comReferencia, children }: Props) {
  const mudarFiltro = <K extends keyof Filtros>(chave: K, valor: Filtros[K]) =>
    onChange({ ...filtros, [chave]: valor });

  return (
    <Card withBorder radius="md" padding="sm">
      <SimpleGrid cols={{ base: 2, sm: 4 }}>
        <Select
          label="UF"
          data={ufs}
          value={filtros.uf}
          onChange={(v) => mudarFiltro('uf', v)}
          clearable
          placeholder="Todas"
        />
        <NumberInput
          label="Distância máx. (km)"
          value={filtros.distanciaMaxKm ?? ''}
          onChange={(v) => mudarFiltro('distanciaMaxKm', typeof v === 'number' ? v : null)}
          min={0}
          allowNegative={false}
          disabled={!comReferencia}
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
      {children}
    </Card>
  );
}
