import { useCallback, useEffect, useMemo, useState } from 'react';
import { Center, Loader } from '@mantine/core';

import { criarCliente } from './api/client';
import { resolverUrlPadrao, type UrlResolvida } from './api/url';
import { SessaoContexto, verificarAcesso, type Sessao } from './auth/sessao';
import { lerToken, lerUrlSalva, salvarToken, salvarUrl } from './auth/storage';
import { TokenGate } from './auth/TokenGate';
import { Painel } from './features/Painel';

// Raiz do app: sem token, o TokenGate; com token, o painel. Um 401 em qualquer chamada apaga o
// token e volta ao gate (D115 item 4). Sem roteador: a navegação é estado (D115 item 13).

type Estado =
  | { fase: 'carregando' }
  | { fase: 'gate'; urlAtual: UrlResolvida; urlPadrao: UrlResolvida; aviso: string | null }
  | { fase: 'dentro'; baseUrl: string; token: string };

async function estadoInicial(aviso: string | null): Promise<Estado> {
  const urlPadrao = await resolverUrlPadrao();
  const salva = lerUrlSalva();
  const urlAtual: UrlResolvida = salva ? { url: salva, origem: 'salva' } : urlPadrao;
  const token = aviso ? null : lerToken();
  if (token) return { fase: 'dentro', baseUrl: urlAtual.url, token };
  return { fase: 'gate', urlAtual, urlPadrao, aviso };
}

export function App() {
  const [estado, setEstado] = useState<Estado>({ fase: 'carregando' });

  const irAoGate = useCallback((aviso: string | null) => {
    setEstado({ fase: 'carregando' });
    void estadoInicial(aviso).then(setEstado);
  }, []);

  useEffect(() => {
    let cancelado = false;
    void estadoInicial(null).then((e) => {
      if (!cancelado) setEstado(e);
    });
    return () => {
      cancelado = true;
    };
  }, []);

  const sessao = useMemo<Sessao | null>(() => {
    if (estado.fase !== 'dentro') return null;
    const sair = () => {
      salvarToken(null);
      irAoGate(null);
    };
    const cliente = criarCliente({
      baseUrl: estado.baseUrl,
      token: estado.token,
      aoNaoAutorizar: () => {
        salvarToken(null);
        irAoGate('A API recusou o token (401). Informe-o de novo.');
      },
    });
    return { cliente, sair };
  }, [estado, irAoGate]);

  if (estado.fase === 'carregando') {
    return (
      <Center h="100vh">
        <Loader aria-label="Carregando" />
      </Center>
    );
  }

  if (estado.fase === 'gate') {
    return (
      <TokenGate
        urlAtual={estado.urlAtual}
        urlPadrao={estado.urlPadrao}
        aviso={estado.aviso}
        verificar={(url, token) => verificarAcesso(url, token)}
        onEntrar={(url, urlEhPadrao, token) => {
          salvarUrl(urlEhPadrao ? null : url);
          salvarToken(token);
          setEstado({ fase: 'dentro', baseUrl: url, token });
        }}
      />
    );
  }

  return (
    <SessaoContexto.Provider value={sessao}>
      <Painel />
    </SessaoContexto.Provider>
  );
}
