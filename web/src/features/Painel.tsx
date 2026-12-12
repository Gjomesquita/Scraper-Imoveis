import { useState } from 'react';
import { AppShell, Button, Container, Group, Tabs, Title } from '@mantine/core';

import type { Monitoramento } from '../api/servicos';
import { useSessao } from '../auth/sessao';
import { BuscaPage } from './busca/BuscaPage';
import { MonitoramentoForm } from './monitoramentos/MonitoramentoForm';
import { MonitoramentosPage } from './monitoramentos/MonitoramentosPage';
import { OfertasPage } from './ofertas/OfertasPage';

// Telas da S9 (D115 item 1), trocadas por estado, sem roteador (D115 item 13). A aba "Busca
// avulsa" (D118) fica ao lado dos monitoramentos e guarda o próprio estado.
type Tela =
  { nome: 'monitoramentos' } | { nome: 'novo' } | { nome: 'ofertas'; monitoramento: Monitoramento };

export function Painel() {
  const { sair } = useSessao();
  const [tela, setTela] = useState<Tela>({ nome: 'monitoramentos' });
  const [aba, setAba] = useState<string | null>('monitoramentos');
  const voltar = () => setTela({ nome: 'monitoramentos' });

  return (
    <AppShell header={{ height: 56 }} padding="md">
      <AppShell.Header>
        <Group h="100%" px="md" justify="space-between" wrap="nowrap">
          <Title order={1} size="h4">
            Scraper Searcher — Imóveis
          </Title>
          <Button variant="subtle" size="compact-sm" onClick={sair}>
            Sair
          </Button>
        </Group>
      </AppShell.Header>
      <AppShell.Main>
        <Container size="lg" px={0}>
          <Tabs value={aba} onChange={setAba} keepMounted>
            <Tabs.List mb="md">
              <Tabs.Tab value="monitoramentos">Monitoramentos</Tabs.Tab>
              <Tabs.Tab value="busca">Busca avulsa</Tabs.Tab>
            </Tabs.List>
            <Tabs.Panel value="monitoramentos">
              {tela.nome === 'monitoramentos' && (
                <MonitoramentosPage
                  aoCriar={() => setTela({ nome: 'novo' })}
                  aoVerOfertas={(monitoramento) => setTela({ nome: 'ofertas', monitoramento })}
                />
              )}
              {tela.nome === 'novo' && <MonitoramentoForm aoSalvar={voltar} aoCancelar={voltar} />}
              {tela.nome === 'ofertas' && (
                <OfertasPage monitoramento={tela.monitoramento} aoVoltar={voltar} />
              )}
            </Tabs.Panel>
            <Tabs.Panel value="busca">
              <BuscaPage />
            </Tabs.Panel>
          </Tabs>
        </Container>
      </AppShell.Main>
    </AppShell>
  );
}
