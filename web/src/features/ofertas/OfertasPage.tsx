import { useEffect, useMemo, useState } from 'react';
import { Alert, Button, Group, Loader, Stack, Switch, Text, Title } from '@mantine/core';

import {
  listarOfertas,
  marcarExclusao,
  marcarFavorito,
  type Monitoramento,
  type Oferta,
} from '../../api/servicos';
import { useSessao } from '../../auth/sessao';
import { buscarMunicipio } from '../../geo/proximidade';
import { useMunicipios } from '../../geo/useMunicipios';
import { CartaoOferta } from './CartaoOferta';
import {
  comDistancia,
  FILTROS_VAZIOS,
  filtrarOfertas,
  LIMITE_DISTANCIA_KM,
  ufsDaLista,
  type Filtros,
} from './filtros';
import { FiltrosOfertas } from './FiltrosOfertas';

// Ofertas do monitoramento (D115 item 1): cor de distância até a cidade de referência (escala
// até 100 km, D115 item 6), filtros no front (D115 item 9), favorito e exclusão por
// monitoramento (I9; D113, nota do contrato: o front relê a lista depois de cada marca).

interface Props {
  monitoramento: Monitoramento;
  aoVoltar: () => void;
}

export function OfertasPage({ monitoramento, aoVoltar }: Props) {
  const { cliente } = useSessao();
  const { indice } = useMunicipios();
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

  const referencia = useMemo(
    () => buscarMunicipio(indice, monitoramento.referencia_cidade, monitoramento.referencia_uf),
    [indice, monitoramento.referencia_cidade, monitoramento.referencia_uf],
  );
  const linhas = useMemo(
    () => filtrarOfertas(comDistancia(ofertas ?? [], referencia, indice), filtros),
    [ofertas, referencia, indice, filtros],
  );

  const marcar = async (acao: () => Promise<unknown>) => {
    try {
      await acao();
      setErro(null);
      setVersao((v) => v + 1);
    } catch (e) {
      setErro(e instanceof Error ? e.message : String(e));
    }
  };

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
      <Text size="sm" c="dimmed">
        {monitoramento.referencia_cidade
          ? `Distância até ${monitoramento.referencia_cidade} - ${monitoramento.referencia_uf ?? ''}: verde perto, vermelho a partir de ${LIMITE_DISTANCIA_KM} km.`
          : 'Sem cidade de referência: as ofertas ficam sem distância.'}
      </Text>

      <FiltrosOfertas
        filtros={filtros}
        onChange={setFiltros}
        ufs={ufsDaLista(ofertas ?? [])}
        comReferencia={!!referencia}
      >
        <Switch
          mt="sm"
          label="Mostrar excluídas"
          checked={incluirExcluidos}
          onChange={(e) => setIncluirExcluidos(e.currentTarget.checked)}
        />
      </FiltrosOfertas>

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

      {linhas.map((linha) => (
        <CartaoOferta
          key={linha.oferta.anuncio_id}
          linha={linha}
          acoes={{
            aoFavoritar: (favorito) =>
              marcar(() =>
                marcarFavorito(cliente, monitoramento.id, linha.oferta.anuncio_id, favorito),
              ),
            aoExcluir: (excluido, motivo) =>
              marcar(() =>
                marcarExclusao(
                  cliente,
                  monitoramento.id,
                  linha.oferta.anuncio_id,
                  excluido,
                  motivo,
                ),
              ),
          }}
        />
      ))}
    </Stack>
  );
}
