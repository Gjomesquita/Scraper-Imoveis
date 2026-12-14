import { useEffect, useState } from 'react';
import { Alert, AppShell, Button, Container, Group, Stack, Title } from '@mantine/core';

import { obterMonitoramento, type Monitoramento } from '../api/servicos';
import { useSessao } from '../auth/sessao';
import { MonitoramentoForm } from './monitoramentos/MonitoramentoForm';
import { MonitoramentosPage } from './monitoramentos/MonitoramentosPage';
import { NotificacoesControle } from './notificacoes/NotificacoesControle';
import { OfertasPage } from './ofertas/OfertasPage';

// Telas da S9 (D115 item 1), trocadas por estado, sem roteador (D115 item 13). Na S10, o controle
// de notificações fica na tela de monitoramentos e o link `/?monitoramento={id}` das
// notificações abre as ofertas desse monitoramento (D124).
type Tela =
  | { nome: 'monitoramentos' }
  | { nome: 'novo' }
  | { nome: 'ofertas'; monitoramento: Monitoramento };

interface Props {
  /** Id vindo de `?monitoramento=` na URL, ainda não aberto. */
  monitoramentoDoLink?: number | null;
  /** Chamado quando o link foi aberto (ou falhou): tira o parâmetro da URL. */
  aoConsumirLink?: () => void;
}

export function Painel({ monitoramentoDoLink = null, aoConsumirLink }: Props) {
  const { sair, autenticacao, cliente } = useSessao();
  const [tela, setTela] = useState<Tela>({ nome: 'monitoramentos' });
  const [avisoLink, setAvisoLink] = useState<string | null>(null);
  const voltar = () => setTela({ nome: 'monitoramentos' });

  useEffect(() => {
    if (monitoramentoDoLink === null) return;
    let cancelado = false;
    obterMonitoramento(cliente, monitoramentoDoLink)
      .then((monitoramento) => {
        if (cancelado) return;
        setTela({ nome: 'ofertas', monitoramento });
        aoConsumirLink?.();
      })
      .catch((e: unknown) => {
        if (cancelado) return;
        const motivo = e instanceof Error ? e.message : String(e);
        setAvisoLink(`Não foi possível abrir o monitoramento ${monitoramentoDoLink} do link: ${motivo}`);
        aoConsumirLink?.();
      });
    return () => {
      cancelado = true;
    };
  }, [cliente, monitoramentoDoLink, aoConsumirLink]);

  return (
    <AppShell header={{ height: 56 }} padding="md">
      <AppShell.Header>
        <Group h="100%" px="md" justify="space-between" wrap="nowrap">
          <Title order={1} size="h4">
            Scraper Searcher — Imóveis
          </Title>
          <Button variant="subtle" size="compact-sm" onClick={sair}>
            {autenticacao === 'desligada' ? 'Trocar API' : 'Sair'}
          </Button>
        </Group>
      </AppShell.Header>
      <AppShell.Main>
        <Container size="lg" px={0}>
          {avisoLink && (
            <Alert color="red" withCloseButton onClose={() => setAvisoLink(null)} mb="md">
              {avisoLink}
            </Alert>
          )}
          {tela.nome === 'monitoramentos' && (
            <Stack>
              <NotificacoesControle />
              <MonitoramentosPage
                aoCriar={() => setTela({ nome: 'novo' })}
                aoVerOfertas={(monitoramento) => setTela({ nome: 'ofertas', monitoramento })}
              />
            </Stack>
          )}
          {tela.nome === 'novo' && <MonitoramentoForm aoSalvar={voltar} aoCancelar={voltar} />}
          {tela.nome === 'ofertas' && (
            <OfertasPage monitoramento={tela.monitoramento} aoVoltar={voltar} />
          )}
        </Container>
      </AppShell.Main>
    </AppShell>
  );
}
