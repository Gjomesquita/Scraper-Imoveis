import { useState } from 'react';
import { Alert, Button, Container, Paper, PasswordInput, Stack, Text, TextInput, Title } from '@mantine/core';
import { useForm } from '@mantine/form';

import { ErroApi } from '../api/client';
import { normalizarUrl, type UrlResolvida } from '../api/url';
import { TokenFaltando } from './sessao';

// Primeira tela (D115 item 1, `05` seção 3.4): URL da API e token. A URL começa com a que vale
// agora (salva, config.json, VITE_API_URL ou mesma origem); o token vai no localStorage (D29).
// Se o /health da URL disser que a autenticação está desligada, o token não é pedido (D122).

interface Props {
  /** URL em uso agora, com a origem dela. */
  urlAtual: UrlResolvida;
  /** URL que vale sem o valor salvo: se a pessoa a mantém, nada é salvo. */
  urlPadrao: UrlResolvida;
  /** Aviso ao voltar ao gate (por exemplo, token recusado com 401). */
  aviso?: string | null;
  /**
   * Confere URL e token e devolve o token a usar (`null` com a autenticação desligada); lança
   * `TokenFaltando` ou `ErroApi` se não der para entrar.
   */
  verificar: (url: string, token: string) => Promise<string | null>;
  onEntrar: (url: string, urlEhPadrao: boolean, token: string | null) => void;
}

const DESCRICAO_ORIGEM: Record<UrlResolvida['origem'], string> = {
  salva: 'salva neste navegador',
  'config.json': 'do /config.json',
  VITE_API_URL: 'do build (VITE_API_URL)',
  'mesma origem': 'mesma origem do app',
};

export function TokenGate({ urlAtual, urlPadrao, aviso, verificar, onEntrar }: Props) {
  const [erro, setErro] = useState<string | null>(null);
  const [conferindo, setConferindo] = useState(false);
  const form = useForm({
    mode: 'controlled',
    initialValues: { url: urlAtual.url, token: '' },
    validate: {
      url: (v) => (!v.trim() || /^https?:\/\//.test(v.trim()) ? null : 'Use http:// ou https://'),
    },
  });

  const entrar = form.onSubmit(async ({ url, token }) => {
    // Campo vazio = padrão (config.json → VITE_API_URL → mesma origem).
    const base = url.trim() ? normalizarUrl(url) : urlPadrao.url;
    setConferindo(true);
    setErro(null);
    try {
      const usado = await verificar(base, token);
      onEntrar(base, base === urlPadrao.url, usado);
    } catch (e) {
      if (e instanceof TokenFaltando) form.setFieldError('token', e.message);
      else if (e instanceof ErroApi && e.status === 401) setErro('A API recusou o token (401).');
      else setErro(e instanceof Error ? e.message : String(e));
      setConferindo(false);
    }
  });

  const padrao = urlPadrao.url || '(mesma origem)';

  return (
    <Container size={440} py="xl">
      <Title order={1} size="h2" mb="xs">
        Scraper Searcher — Imóveis
      </Title>
      <Text c="dimmed" mb="lg">
        Informe a URL da API e o token (o mesmo de IMOVEIS_API_TOKEN no servidor). Se o servidor
        estiver com IMOVEIS_AUTH=desligada, o token não é preciso.
      </Text>
      <Paper withBorder p="lg" radius="md">
        <form onSubmit={entrar} noValidate>
          <Stack>
            {aviso && (
              <Alert color="yellow" title="Entre de novo">
                {aviso}
              </Alert>
            )}
            <TextInput
              label="URL da API"
              description={`Vazio usa o padrão: ${padrao} (${DESCRICAO_ORIGEM[urlPadrao.origem]}).`}
              placeholder={urlPadrao.url || 'https://...'}
              key={form.key('url')}
              {...form.getInputProps('url')}
            />
            <PasswordInput
              label="Token"
              description="Pode ficar vazio se a API estiver sem token."
              autoComplete="current-password"
              key={form.key('token')}
              {...form.getInputProps('token')}
            />
            {erro && (
              <Alert color="red" title="Não foi possível entrar">
                {erro}
              </Alert>
            )}
            <Button type="submit" loading={conferindo}>
              Entrar
            </Button>
          </Stack>
        </form>
      </Paper>
    </Container>
  );
}
