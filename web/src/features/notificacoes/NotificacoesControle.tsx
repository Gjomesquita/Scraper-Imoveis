import { useEffect, useMemo, useState } from 'react';
import { Alert, Badge, Button, Card, Group, Loader, Stack, Text, Title } from '@mantine/core';

import { enviarTestePush } from '../../api/push';
import { useSessao } from '../../auth/sessao';
import {
  MOTIVO_SEM_SW,
  ambienteDoNavegador,
  ativar,
  desativar,
  lerEstado,
  type AmbientePush,
  type EstadoPush,
} from './inscricao';

// Controle das notificações push (S10, D124; `05` seção 3.3, `NotificationSettings` adaptado):
// mostra o estado e ativa, desativa ou envia um teste. A permissão só é pedida no clique.

const ROTULO: Record<EstadoPush['tipo'], { texto: string; cor: string }> = {
  nao_suportado: { texto: 'Indisponíveis', cor: 'gray' },
  bloqueado: { texto: 'Bloqueadas', cor: 'red' },
  desativado: { texto: 'Desativadas', cor: 'gray' },
  ativado: { texto: 'Ativadas', cor: 'green' },
};

interface Aviso {
  cor: 'green' | 'red';
  texto: string;
}

type Acao = 'ativar' | 'desativar' | 'teste';

const mensagem = (e: unknown) => (e instanceof Error ? e.message : String(e));

interface Props {
  /** Para os testes; por padrão, o do navegador. */
  ambiente?: AmbientePush;
}

export function NotificacoesControle({ ambiente }: Props) {
  const { cliente } = useSessao();
  const amb = useMemo(() => ambiente ?? ambienteDoNavegador(), [ambiente]);
  const [estado, setEstado] = useState<EstadoPush | null>(null);
  const [ocupado, setOcupado] = useState<Acao | null>(null);
  const [aviso, setAviso] = useState<Aviso | null>(null);

  useEffect(() => {
    let cancelado = false;
    const reler = () => {
      lerEstado(amb)
        .then((e) => {
          if (!cancelado) setEstado(e);
        })
        .catch(() => {
          if (!cancelado) setEstado({ tipo: 'nao_suportado', motivo: MOTIVO_SEM_SW });
        });
    };
    reler();
    // Na primeira visita o service worker assume a página depois do carregamento.
    amb.serviceWorker?.addEventListener?.('controllerchange', reler);
    return () => {
      cancelado = true;
      amb.serviceWorker?.removeEventListener?.('controllerchange', reler);
    };
  }, [amb]);

  const agir = async (acao: Acao) => {
    setOcupado(acao);
    setAviso(null);
    try {
      if (acao === 'ativar') {
        const novo = await ativar(cliente, amb);
        setEstado(novo);
        if (novo.tipo === 'ativado') setAviso({ cor: 'green', texto: 'Notificações ativadas.' });
      } else if (acao === 'desativar') {
        setEstado(await desativar(cliente, amb));
      } else {
        const r = await enviarTestePush(cliente);
        setAviso({
          cor: r.falhas > 0 || r.enviadas === 0 ? 'red' : 'green',
          texto: `Teste: ${r.enviadas} enviada(s), ${r.falhas} falha(s).`,
        });
      }
    } catch (e) {
      const prefixo = { ativar: 'ativar', desativar: 'desativar', teste: 'enviar o teste' }[acao];
      setAviso({ cor: 'red', texto: `Não foi possível ${prefixo}: ${mensagem(e)}` });
      const atual = await lerEstado(amb).catch(() => null);
      if (atual) setEstado(atual);
    } finally {
      setOcupado(null);
    }
  };

  const rotulo = estado ? ROTULO[estado.tipo] : null;

  return (
    <Card withBorder radius="md" padding="md">
      <Stack gap="xs">
        <Group gap="xs">
          <Title order={2} size="h4">
            Notificações
          </Title>
          {rotulo && (
            <Badge color={rotulo.cor} variant="light">
              {rotulo.texto}
            </Badge>
          )}
        </Group>
        {estado === null && <Loader size="sm" aria-label="Verificando notificações" />}
        {estado?.tipo === 'nao_suportado' && (
          <Text size="sm" c="dimmed">
            {estado.motivo}
          </Text>
        )}
        {estado?.tipo === 'bloqueado' && (
          <Text size="sm" c="dimmed">
            O navegador bloqueou as notificações deste site. Libere-as nas configurações do site e
            recarregue a página.
          </Text>
        )}
        {estado?.tipo === 'desativado' && (
          <Text size="sm" c="dimmed">
            Receba um aviso neste aparelho quando um monitoramento achar imóveis novos ou quedas de
            preço.
          </Text>
        )}
        {estado?.tipo === 'ativado' && (
          <Text size="sm" c="dimmed">
            Este aparelho recebe os avisos dos monitoramentos com notificação ligada.
          </Text>
        )}
        {aviso && (
          <Alert color={aviso.cor} withCloseButton onClose={() => setAviso(null)}>
            {aviso.texto}
          </Alert>
        )}
        {(estado?.tipo === 'desativado' || estado?.tipo === 'ativado') && (
          <Group gap="xs">
            {estado.tipo === 'desativado' ? (
              <Button size="xs" loading={ocupado === 'ativar'} onClick={() => void agir('ativar')}>
                Ativar notificações
              </Button>
            ) : (
              <>
                <Button
                  size="xs"
                  variant="light"
                  loading={ocupado === 'teste'}
                  disabled={ocupado !== null}
                  onClick={() => void agir('teste')}
                >
                  Enviar teste
                </Button>
                <Button
                  size="xs"
                  variant="default"
                  loading={ocupado === 'desativar'}
                  disabled={ocupado !== null}
                  onClick={() => void agir('desativar')}
                >
                  Desativar
                </Button>
              </>
            )}
          </Group>
        )}
      </Stack>
    </Card>
  );
}
