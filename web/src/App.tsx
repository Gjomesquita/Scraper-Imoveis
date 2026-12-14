import { useCallback, useEffect, useMemo, useState } from 'react';
import { Center, Loader } from '@mantine/core';

import { criarCliente } from './api/client';
import { resolverUrlPadrao, type UrlResolvida } from './api/url';
import { lerModo, SessaoContexto, verificarAcesso, type Sessao } from './auth/sessao';
import { lerToken, lerUrlSalva, salvarToken, salvarUrl } from './auth/storage';
import { TokenGate } from './auth/TokenGate';
import { lerMonitoramentoDaUrl, limparMonitoramentoDaUrl } from './features/linkMonitoramento';
import { Painel } from './features/Painel';

// Raiz do app: sem token, o TokenGate; com token, o painel. Um 401 em qualquer chamada apaga o
// token e volta ao gate (D115 item 4). Sem roteador: a navegação é estado (D115 item 13).
// Se o /health disser que a autenticação está desligada, o app entra direto e sem token; se o
// /health não responder, vale o modo token (D122 itens 4 e 9).
// O link `/?monitoramento={id}` das notificações (D124) é lido ao abrir e fica pendente até o
// painel abrir as ofertas desse monitoramento, mesmo que antes passe pelo TokenGate.

type Estado =
  | { fase: 'carregando' }
  | { fase: 'gate'; urlAtual: UrlResolvida; urlPadrao: UrlResolvida; aviso: string | null }
  | { fase: 'dentro'; baseUrl: string; token: string | null };

/** `gate`: vai ao TokenGate mesmo com token salvo ou API sem token ("Sair", "Trocar API"). */
async function estadoInicial(aviso: string | null, gate = false): Promise<Estado> {
  const urlPadrao = await resolverUrlPadrao();
  const salva = lerUrlSalva();
  const urlAtual: UrlResolvida = salva ? { url: salva, origem: 'salva' } : urlPadrao;
  if (!aviso && !gate) {
    if ((await lerModo(urlAtual.url)) === 'desligada') {
      return { fase: 'dentro', baseUrl: urlAtual.url, token: null };
    }
    const token = lerToken();
    if (token) return { fase: 'dentro', baseUrl: urlAtual.url, token };
  }
  return { fase: 'gate', urlAtual, urlPadrao, aviso };
}

export function App() {
  const [estado, setEstado] = useState<Estado>({ fase: 'carregando' });
  const [linkMonitoramento, setLinkMonitoramento] = useState(() => lerMonitoramentoDaUrl());

  const consumirLink = useCallback(() => {
    setLinkMonitoramento(null);
    limparMonitoramentoDaUrl();
  }, []);

  const irAoGate = useCallback((aviso: string | null) => {
    setEstado({ fase: 'carregando' });
    void estadoInicial(aviso, true).then(setEstado);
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
    const semToken = estado.token === null;
    const sair = () => {
      // Sem token não há o que apagar: "Trocar API" só volta ao gate (D122 item 8).
      if (!semToken) salvarToken(null);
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
    return { cliente, autenticacao: semToken ? 'desligada' : 'token', sair };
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
          if (token) salvarToken(token);
          setEstado({ fase: 'dentro', baseUrl: url, token });
        }}
      />
    );
  }

  return (
    <SessaoContexto.Provider value={sessao}>
      <Painel monitoramentoDoLink={linkMonitoramento} aoConsumirLink={consumirLink} />
    </SessaoContexto.Provider>
  );
}
