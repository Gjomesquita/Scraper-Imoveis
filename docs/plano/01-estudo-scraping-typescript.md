# Estudo técnico 01 — Motor de scraping declarativo em TypeScript (Node, CLI e celular)

Data do estudo: 2026-12-03. Todas as consultas web foram feitas nesta data (ver seção 8).
Convenção: **[V]** = verificado em página/registro aberto; **[NV]** = não verificado (inferência, conhecimento geral ou página que não confirmou).

---

## 0. Resumo executivo

1. **O motor (spec declarativa, parsing, extração, pipeline, normalizadores) é 100% portável para TS** e pode rodar em Node, CLI e dentro do app (WebView do Capacitor). Isso é fácil e de baixo risco.
2. **O que NÃO é portável é o anti-bot.** A impersonation de TLS (curl-impersonate/impit) é binário nativo para Linux/macOS/Windows. No celular não existe equivalente garantido: o HTTP nativo do Capacitor/RN não tem fingerprint de Chrome [NV]. Por isso a arquitetura correta é `Fetcher` injetável, com o anti-bot concentrado no Fetcher de servidor.
3. **PoC-1 real (feita neste estudo): FALHOU nesta máquina.** `impit@0.14.9` com `browser: 'chrome'`, Node 22.16.0, Windows 11, uma requisição à listagem de aluguel da OLX retornou **HTTP 403 com página de bloqueio da Cloudflare** ("Sorry, you have been blocked", Ray ID `a646f9ceab2cd8cb`). É inconclusivo: não comparei com curl_cffi do mesmo IP (a regra permitia uma única requisição). Pode ser IP, perfil do impit ou ambos. A PoC-1 precisa de um A/B antes de qualquer decisão (seção 7).
4. **robots.txt da OLX** (lido; ver seção 2.0): não há regra para `/imoveis`, mas há `Disallow` para quase todos os parâmetros de query de busca, **inclusive `o=` (paginação), `ps=`/`pe=` (preço), `rs=`/`re=`, `sf=`**. O motor Python atual usa `ps/pe/rs/re` na URL. Isso vira requisito de design (filtrar do lado do cliente; caminho sem query; paginação por outro meio ou aceitar só página 1).
5. **Recomendação condicional**: TS para o motor, sim. Para o fetch anti-bot, decidir pelo resultado da PoC-1 (seção 6).
6. **Celular**: busca avulsa sob demanda é plausível (a validar na PoC-3). Monitoramento agendado confiável com push **exige servidor** (seção 4.5).

---

## 1. TLS/HTTP fingerprint impersonation em Node/TypeScript

### 1.1 Referência: curl_cffi (Python, o que usamos hoje)
- lexiforest/curl_cffi: MIT, 47 perfis de fingerprint, v0.17.0 (usa curl-impersonate 2.3.0 / curl 8.23.0), última release listada v0.17.1b1 (beta, 29/nov). Linux, macOS e Windows "out of the box". [V — github.com/lexiforest/curl_cffi e /releases]
- Também permite `ja3`, `akamai`, `extra_fp` customizados. [V]

### 1.2 Alternativas em Node (versões = dist-tag `latest` do registro npm, em 2026-12-03)

| Opção | Versão / data | Como funciona | Windows | Manutenção | Risco / nota |
|---|---|---|---|---|---|
| **impit** (Apify) | 0.14.9 / 2026-11-11, Apache-2.0 [V registro] | Rust + napi-rs, API estilo `fetch`; TLS **e** HTTP/2 (e HTTP/3 opcional) [V docs] | **Sim** (win32 x64/arm64; instalei `impit-win32-x64-msvc` localmente) [V] | Ativa; é o cliente HTTP padrão do Crawlee v4 [V crawlee.dev] | Só perfis "chrome"/"firefox" na doc JS; docs/benchmarks são do próprio fornecedor; **na minha PoC deu 403 na OLX** |
| **curl-impersonate (lexiforest)** — binário/lib | README v2.3.0 (curl 8.23.0); 568 commits [V] | Curl patchado (BoringSSL/NSS); Chrome 99–152, Safari até 27, Firefox 133–155 [V] | Sim (targets Windows 10 listados) [V] | "Fork ativo" [V] | Base do curl_cffi. Em Node exige binding ou subprocesso |
| **node-libcurl-ja3** | 5.2.2 / 2026-02-13, MIT [V registro] | Fork de node-libcurl com patches do curl-impersonate; prebuilds p/ Node 20/22/24 [V] | **NÃO** (só Linux x64 glibc e macOS Apple Silicon) [V] | Incerta (1 issue aberta, 37 estrelas) [V] | Sem worker threads; sem Windows |
| **impers** | 0.1.3 / 2026-10-30, MIT [V registro] | "Port TS do curl_cffi" via koffi sobre curl-impersonate (descrição de busca) [NV: não abri o repo, URL tentada deu 404] | [NV] | [NV] | Imaturo (0.1.x); só como candidato |
| **node-curl-impersonate** | 1.5.4 / **2024-11-06** [V registro] | Binding de curl-impersonate; só Linux/macOS segundo tutorial [NV: não abri] | Não (segundo tutorial) [NV] | Parada desde 2024 | Evitar |
| **node-libcurl-impersonate** | 2.3.5 / **2022-10-23** [V registro] | idem | [NV] | Abandonada | Evitar |
| **CycleTLS** | 2.0.5 / 2025-10-02, **GPL-3.0** [V registro/GitHub] | Binário Go como subprocesso + wrapper Node; JA3/JA4, HTTP/2, HTTP/3 [V] | Sim (build amd64) [V] | 162 commits, 61 issues abertas [V]; página de releases do GitHub vazia | **GPL-3.0** é problema se o projeto open source tiver outra licença; subprocesso |
| **got-scraping** | 4.2.2 / 2026-10-06 [V registro] | got + header-generator; HTTP/2 via ALPN e "TLS config atualizada", **sem** impersonation exata [V] | Sim | **EOL**: o README manda usar impit [V] | Só headers; não resolve TLS fingerprint |
| **header-generator** | 3.0.0 / 2026-12-02 [V registro] | Gera cabeçalhos coerentes (Chrome/Firefox/etc.) | Sim | Ativa | Só camada HTTP; complemento, não solução |
| **undici/fetch nativo** | undici 8.14.0 / 2026-11-27 [V registro] | Cliente padrão do Node | Sim | Ativa | Fingerprint de Node/OpenSSL, trivialmente identificável; ajustar `ciphers` não replica ordem de extensões/HTTP2 settings do Chrome [NV como afirmação geral] |

### 1.3 Dá para atingir o que curl_cffi faz em Node?
- **Em tese sim**: impit (Rust, TLS+HTTP/2) e curl-impersonate via binding cobrem o mesmo conceito. No **Windows**, o único caminho com binário pronto e API moderna é o **impit** (node-libcurl-ja3 não tem Windows; CycleTLS é GPL).
- **Em prática, não está provado para a OLX.** Minha PoC com impit deu bloqueio Cloudflare. Possíveis causas (todas [NV]): (a) perfil "chrome" do impit difere do chrome110 do curl_cffi em algum detalhe (ordem de cabeçalhos HTTP/2, ALPS, etc.); (b) reputação do IP desta máquina neste momento; (c) a Cloudflare da OLX endureceu desde que o Busca-rodas foi validado. O A/B resolve (a) vs (b)+(c).
- A Cloudflare documenta que usa JA3/JA4 como sinais de Bot Management, derivando "JA4 Signals" agregados [V developers.cloudflare.com]. A página não diz que é o único sinal; também existem JS challenge, cookies e reputação de IP [NV como lista completa]. Logo, **fingerprint correto é necessário, não suficiente**.

### 1.4 Critério de PoC-1 (baixar a página de busca da OLX Imóveis do Node)
Aceite: ≥ 8 de 10 requisições espaçadas (≥ 5 s, em ≥ 2 dias diferentes, mesmo IP) retornam HTTP 200 com HTML contendo `self.__next_f.push` e pelo menos um anúncio com `"ads":[`. **Comparativo obrigatório**: rodar o mesmo URL/IP com `curl_cffi impersonate="chrome110"` no mesmo minuto; se curl_cffi passa e impit não, testar `impit` com versão de Chrome explícita (se suportado) e depois `impers`/curl-impersonate. Registrar status, Ray ID de bloqueios e `cf-ray`. Respeitar robots (usar caminho sem query).

---

## 2. Parsing de HTML e extração em TS

### 2.0 robots.txt da OLX (lido em 2026-12-03)
Obtido com `curl` simples (o WebFetch recebeu 403). HTTP 200, um único bloco `User-agent: *`, ~600 linhas de `Disallow`, sitemaps por UF.
- **Nenhuma linha contém "imoveis"** (0 ocorrências). As rotas `/imoveis/...` não são bloqueadas por caminho.
- Bloqueios relevantes (padrões com wildcard): `/*?*o=*` (**paginação**), `/*?*ps=*`, `/*?*pe=*` (preço), `/*?*rs=*`, `/*?*re=*`, `/*?*ros=*`, `/*?*sf=*`, `/*?*bae=*`, `/*?*bas=*`, `/*?*estado-*`, `/q/*`, além de utm_*, ids de tracking, `/cp/`, `/aw/`, `/redir/` etc.
- Consequência: **buscar por caminho sem query** (ex.: `/imoveis/aluguel/estado-sp/...`) é compatível com o robots; filtros de preço/área e paginação por query não são. O motor deve (1) filtrar preço/área **depois** da extração (o Python já tem `_filter_price_range`), (2) tratar paginação como capacidade opt-in com aviso de conformidade, não padrão.
- robots.txt não é lei, mas é a regra explícita do site; os Termos de Uso da OLX **não foram verificados** (página deu 403).

### 2.1 Bibliotecas (versões = `latest` do registro, 2026-12-03)

| Lib | Versão / data | Uso | Seletores CSS | Browser / RN / Capacitor | Nota |
|---|---|---|---|---|---|
| **cheerio** | 1.2.0 / 2026-01-23 [V] | API jQuery sobre árvore estática | Sim | Docs exigem **Node ≥ 22.19** [V cheerio.js.org]; funcionamento em RN/Hermes não documentado [NV] | Padrão do ecossistema; bom para servidor/CLI |
| **node-html-parser** | 9.0.10 / 2026-12-03 [V] | Parser rápido, leve, JS puro | Sim (subconjunto) | Sem dependência nativa; em RN/browser deve funcionar [NV, testar] | Candidato para mobile; sem suporte completo a `:contains`, `:has` etc. [NV] |
| **linkedom** | 0.18.15 / 2026-11-01 [V] | DOM "leve" compatível com browser | Sim | JS puro; [NV em RN] | Boa fidelidade de DOM, mais leve que jsdom |
| **jsdom** | 31.0.1 / 2026-11-13 [V] | DOM completo | Sim | Pesado; inadequado p/ mobile | Só se precisar rodar scripts (não é nosso caso) |
| **parse5** | 8.1.1 / 2026-11-07 [V] | Parser spec-compliant (baixo nível) | Não | JS puro | Base de outras libs; sem seletores |
| **htmlparser2** | 12.0.0 / 2026-03-20 [V] | Parser tolerante, streaming | Não (usa css-select via cheerio) | JS puro | Rápido |
| **DOMParser (browser)** | nativo | No WebView do Capacitor / PWA | Sim (`querySelectorAll`) | Nativo, zero bundle | Melhor opção dentro do WebView |

Desempenho: não medi. Afirmações de velocidade entre parsers são [NV]; a PoC-4 deve medir em fixture real de ~1 MB.

**Decisão**: abstrair em `HtmlDoc` (`select(css)`, `attr`, `text`), com adaptador cheerio (Node/CLI) e adaptador DOMParser (WebView). node-html-parser como alternativa para ambientes sem DOM (RN), validando cobertura de seletores contra a spec.

### 2.2 JSONPath / JMESPath

| Lib | Versão / data | Nota |
|---|---|---|
| **jsonpath-plus** | 11.3.0 / 2026-11-03 [V] | Ativa. Atenção: histórico de avaliação de expressões JS (`eval`) em filtros [NV: confirmar na doc da versão e desligar/usar modo seguro] |
| **jmespath** | 0.16.0 / **2022-01-19** [V] | Estável porém parada; expressões mais seguras (sem eval). Sintaxe boa para projeções (`ads[].{id:listId,...}`) |

Para uma spec declarativa e segura (spec pode vir de terceiros no futuro), preferir **JMESPath** ou um mini-DSL próprio de caminhos (`a.b[0].c`) com validação por schema; usar jsonpath-plus só se necessário e sem `eval`.

### 2.3 Extração do JSON embutido (OLX, Next.js)
O projeto atual já faz isso em `Scraper/localizacao.py`: regex `self\.__next_f\.push\(\[1,"((?:[^"\\]|\\.)*)"\]\)` para pegar os blocos, `json.loads('"' + bruto + '"')` para desescapar a string JS, concatenar, e `JSONDecoder.raw_decode` a partir de cada `"ads":[` [V leitura do código local]. A OLX não usa só `__NEXT_DATA__` nesse caminho; o ponto principal é o fluxo RSC.

Formato (fontes públicas, não há spec oficial):
- Cada `self.__next_f.push([1, "<string>"])` carrega um pedaço de texto "Flight"; as linhas têm forma `id:tipo dados`; uma linha pode ser **dividida entre vários push** [V parcial: resultado de busca citando commit #52028 do Next.js e gist de 0xdevalias; o gist consultado confirma `f[1]` string, split por `\n`, parse de JSON por linha, mas **não** documenta tipos de linha — [NV] a gramática completa].
- Não há documento oficial do Next.js que especifique a gramática de linhas [V: busca].

Algoritmo robusto proposto (TS):
1. Extrair com regex ou DOM todos os `<script>` que contenham `self.__next_f.push(`.
2. Para cada um, avaliar o argumento com `JSON.parse` do array (não `eval`): pegar `[1, "..."]` e usar o item `[1]`; ignorar `[0]` (bootstrap) e tratar `[2, ...]` se existir [NV].
3. **Concatenar todas as strings antes de procurar**, pois blocos podem cortar um JSON ao meio.
4. Localizar chaves-alvo (`"ads":[`) e decodificar com um *balanced-bracket scanner* que respeite strings/escapes (equivalente ao `raw_decode`), ou usar `JSON.parse` incremental sobre o recorte.
5. Falha em silêncio controlado: se o formato mudar, retornar vazio + evento de log `payload_format_changed` e cair para seletores CSS (fallback), como o Python faz.
6. Cobrir com golden files (fixtures HTML salvas) e teste que quebra se a contagem de anúncios cair a zero.

Alternativa: `__NEXT_DATA__` (`<script id="__NEXT_DATA__" type="application/json">`) é JSON puro → `JSON.parse`; o motor deve ter *extractor* `next_data` e *extractor* `next_flight`. Se a OLX usa um, outro ou ambos hoje: **[NV]** (não consegui baixar a página, ver PoC-1).

---

## 3. Frameworks de crawling e renderização

| Ferramenta | Versão / data | O que é | Peso | Quando usar |
|---|---|---|---|---|
| **Crawlee** | 4.0.0 / 2026-12-03 [V registro] | Fila persistente, retries, concorrência adaptativa, proxy, session pool, fingerprints; crawlers HTTP (Cheerio/JSDOM) e de navegador (Playwright/Puppeteer) [V crawlee.dev]. Impit é o cliente HTTP padrão a partir da v4 [V] | Médio/alto; acoplado ao Node e a storage local | Se quisermos fila/retry prontos. Para um motor *declarativo agnóstico*, ele tende a virar o motor em vez de ser um plugin; e **não roda no celular** |
| **Playwright** | 1.65.2 / 2026-12-01 [V registro] | Chromium/Firefox/WebKit headless; Node 22/24/26; Windows 11+, macOS 14+, Debian/Ubuntu [V playwright.dev] | Baixa centenas de MB de navegador (tamanho exato [NV]) | Plugin **opcional** para páginas que exigem JS ou desafio |
| **Puppeteer** | 26.0.0 / 2026-12-02 [V registro] | Chromium/Firefox via CDP | Idem | Alternativa; sem vantagem clara sobre Playwright aqui |

Critério HTTP puro vs navegador:
- **HTTP puro** (padrão): a OLX entrega os dados no HTML/payload [V pelo código atual]. Mais barato, rápido e mais fácil de agendar.
- **Navegador headless**: só como `Fetcher` alternativo (`BrowserFetcher`) quando HTTP puro for bloqueado; tem custo de RAM/CPU, é detectável por outros sinais (headless, `navigator.webdriver`) [NV como lista] e não resolve reputação de IP.
- Recomendação: **não adotar Crawlee como núcleo**. Manter o motor pequeno (zod + p-queue + p-retry) e oferecer um adaptador opcional `@scraper/fetcher-playwright`. Crawlee pode ser reavaliado só para o servidor.

---

## 4. Rodar no celular

### 4.1 Limites gerais
- O motor (JS) roda no celular; o que muda é **quem faz a requisição** e **quando o SO deixa rodar**.
- IP do celular é residencial/móvel (CGNAT): costuma ter melhor reputação que IP de datacenter [NV como afirmação geral] mas não é garantia; além disso, a OLX/Cloudflare vê cada celular como um cliente comum. Bateria e dados móveis precisam de política (Wi-Fi apenas, intervalos longos).

### 4.2 (a) PWA / navegador puro
- Same-origin policy: JS de uma página só lê resposta cross-origin se o servidor enviar `Access-Control-Allow-Origin` [V MDN]. A OLX não é nosso domínio e não vamos assumir que envia esse cabeçalho [NV: não verificado; muito provavelmente não]. Logo `fetch('https://www.olx.com.br/...')` direto **falha por CORS**.
- Alternativa: proxy no nosso servidor (volta ao servidor e ao problema de IP de datacenter).
- TLS é o do navegador (autêntico), mas sem como ler a resposta. Background: Service Worker/Periodic Sync são limitados e dependentes de plataforma [NV; não abri docs].
- **Conclusão**: PWA puro não serve como cliente de scraping direto.

### 4.3 (b) Capacitor
- `CapacitorHttp` (habilitado em `capacitor.config` com `plugins.CapacitorHttp.enabled: true`) faz `fetch`/XHR usar bibliotecas **nativas**; os métodos `request/get/...` funcionam mesmo sem o patch [V capacitorjs.com/docs/apis/http]. A página **não** descreve CORS nem nomeia as bibliotecas nativas; que HTTP nativo evita CORS é consistente com a arquitetura mas **[NV pela doc]** (a doc de React Native afirma que "não há CORS em apps nativos" para XHR [V]).
- Fingerprint TLS do HTTP nativo (Android/iOS) **não é de Chrome** [NV]; pode ser barrado pela Cloudflare. É exatamente o que a PoC-3 mede.
- Android: o app roda em Android System WebView (Chromium) (API 26+) [V capacitorjs.com/docs/android]. Um **WebView oculto como Fetcher** carregaria a página com o TLS/JS do Chromium real, o que tende a passar melhor em anti-bot [NV], mas exige plugin/nativo para ler o HTML de volta e é frágil.
- `@capacitor-community/http` 1.4.1 / 2021 [V registro] está parado; usar o `CapacitorHttp` do core (`@capacitor/core` 9.0.0 / 2026-11-30 [V registro]).
- **Background Runner** (`@capacitor/background-runner` 4.1.0 / 2026-11-30 [V registro]): runtime JS headless **sem DOM**; `fetch` só aceita `method/headers/body` (sem `Request`); contexto novo a cada evento; Android intervalo mínimo 15 min (pode ser adiado por otimização de bateria); iOS decide por uso do app, ~30 s por execução; Android máx. 10 min, recomendado < 30 s; vendors adicionam restrições; não roda no simulador iOS [V capacitorjs.com/docs/apis/background-runner]. Ou seja: **não dá para rodar cheerio/DOM lá**; só parser JS puro e lógica enxuta.
- **WorkManager** (Android): intervalo mínimo periódico 15 min, é o mínimo entre repetições e a execução real depende de constraints e otimizações do sistema [V developer.android.com]. **Doze**: suspende rede e **não deixa JobScheduler rodar; WorkManager usa JobScheduler, então não roda em Doze** exceto nas janelas de manutenção [V developer.android.com]; App Standby pode limitar rede a ~1 vez/dia em apps ociosos [V].
- **iOS BGTaskScheduler**: o sistema decide quando; sem garantia; `BGAppRefreshTask` ~30 s; `BGProcessingTask` mais longo, sob ociosidade/energia [**NV oficial**: a página da Apple só devolveu o título; o resumo é conhecimento geral]. A doc do Expo confirma que no iOS o intervalo curto é frequentemente ignorado e tarefas rodam em janelas como a noite [V docs.expo.dev].

### 4.4 (c) React Native / Expo
- `fetch` nativo; "não há conceito de CORS em apps nativos" (afirmado para XHR) [V reactnative.dev]. Há bugs de cookies/redirect documentados (`redirect: 'manual'` não funciona; cookies "instáveis") [V].
- `expo-background-task` 58.0.14 / 2026-12-02 [V registro]: usa WorkManager/BGTaskScheduler; mínimo 15 min, padrão 12 h; só roda com bateria suficiente/carregando e rede; app encerrado pelo usuário para as tarefas; iOS não funciona em simulador [V docs.expo.dev]. `expo-sqlite` 58.0.18 [V registro].
- cheerio em RN/Hermes: **não verificado**; usar node-html-parser ou fazer parse no servidor.
- Mesma limitação de fingerprint do HTTP nativo [NV].

### 4.5 (d) Conclusão de viabilidade

| Cenário | Viável no celular? | Condição |
|---|---|---|
| Busca avulsa sob demanda (usuário toca em "buscar") | **Provavelmente sim**, no Capacitor (HTTP nativo ou WebView oculto) | PoC-3: 200 + payload sem bloqueio Cloudflare em Android real; senão, a busca passa por servidor |
| Monitoramento agendado (a cada 15–60 min) | **Parcial/best-effort**: o SO pode atrasar ou pular; iOS pior | Aceitar jitter de horas; tarefa < 30 s; checar desempenho de bateria |
| Notificação **confiável e pontual** de novos anúncios | **Não** só com o celular | Exige servidor + push (Web Push/FCM). A própria doc do Android recomenda FCM para entrega durante Doze [V] |
| Motor completo no Background Runner | **Improvável** | Sem DOM, `fetch` limitado, 30 s |

Implicações éticas/legais (não é aconselhamento jurídico): robots.txt restringe parâmetros de busca (2.0); Termos de Uso da OLX **não verificados**; evitar volume (uso pessoal, poucas consultas, backoff, sem coleta em massa nem revenda de dados), não guardar dados pessoais de anunciantes além do necessário (LGPD [NV, não pesquisado]). Distribuir app open source que faz scraping em dispositivos de terceiros multiplica requisições a partir de IPs de usuários finais: risco reputacional/jurídico maior que um servidor único.

---

## 5. Design do motor declarativo em TS

### 5.1 Pacotes e bibliotecas (versões `latest` em 2026-12-03, registro npm [V])

| Necessidade | Escolha sugerida | Alternativas / observação |
|---|---|---|
| Validação da spec | **zod 4.6.7** (MIT) | typebox 1.4.7 (gera JSON Schema nativamente, útil p/ publicar schema da spec); ajv 8.20.0 (JSON Schema) |
| Pipeline async | `AsyncIterable<Offer>` por etapa (`fetch -> parse -> extract -> normalize -> filter`) | Sem lib |
| Rate limit/concorrência por domínio | **p-queue 10.0.0** (interval/intervalCap) uma fila por host | **bottleneck 2.19.5 está sem release desde 2019-08-03** [V registro] (funciona, mas parado); p-limit [NV versão: não consultei] |
| Retry/backoff | **p-retry 9.0.0** (com jitter; respeitar `Retry-After`; **não** retentar 403 de Cloudflare cegamente) | — |
| Log | **pino 10.4.0** | — |
| Testes | **vitest 5.1.2**, fixtures HTML + golden files (`expect(...).toMatchFileSnapshot`) | — |
| CLI | **commander 15.1.0** ou **citty 0.2.2**; saída JSONL (uma oferta/linha) | — |
| Seletores | adaptador cheerio / DOMParser (2.1) | — |
| Caminhos JSON | JMESPath (jmespath 0.16.0, parada) ou mini-DSL próprio | jsonpath-plus 11.3.0 com cuidado com `eval` |
| Monorepo | pnpm workspaces; **turbo 2.11.13** opcional | pnpm/turbo versões do pnpm [NV] |

Estrutura sugerida:
```
packages/
  engine/       # núcleo puro: spec (zod), pipeline, extractors, normalizadores, Fetcher (interface). Sem Node APIs.
  platform/     # fetchers e adaptadores: node-impit, node-undici, capacitor-http, webview, playwright(opt); htmldoc-cheerio, htmldoc-dom
  sites/        # specs declarativas (olx-imoveis.json/.ts) + fixtures + golden
apps/
  cli/          # commander/citty -> JSONL
  server/       # API + agendador + web-push
  web/          # PWA (UI); chama server ou usa engine no Capacitor
  mobile/       # shell Capacitor (ou Expo, se optarem)
```
Interface central (esboço):
```ts
interface Fetcher { fetch(req: {url:string; headers?:Record<string,string>}): Promise<{status:number; headers:Record<string,string>; text:string}> }
```
O `engine` não importa `fs`, `node:*` nem libs nativas: isso é o que garante rodar no WebView.

### 5.2 Persistência
| Ambiente | Opção | Nota |
|---|---|---|
| Servidor | **better-sqlite3 13.2.0** (módulo nativo, síncrono) [V registro]; **drizzle-orm 0.45.4** para schema/migrações | Node 22.16 também tem `node:sqlite`? [NV: não verifiquei estabilidade] |
| Celular (Capacitor) | `@capacitor-community/sqlite` 8.1.1 / 2026-08-06 [V registro] | Nativo; atualização menos frequente |
| Celular (Expo) | `expo-sqlite` 58.0.18 [V registro] | — |
Repositório abstrato (`OfferStore`) no `engine`, com implementações por plataforma.

### 5.3 Agendador e push no servidor
- **croner 11.0.1** (2026-11-14) ou node-cron 4.6.0 (2026-07-05) para uso pessoal [V registro]; **BullMQ 6.7.12** é para filas distribuídas (supõe Redis [NV: não abri doc]) — exagero aqui.
- **web-push 4.0.0** (MPL-2.0, 2026-11-06) [V registro]: VAPID, `sendNotification` [V GitHub]. Observação: Web Push em iOS exige PWA instalada [NV].

---

## 6. TypeScript vs manter Python (para ESTE caso)

| Critério | TypeScript | Python (atual, curl_cffi) |
|---|---|---|
| Anti-bot TLS em desktop/servidor | impit (ok em Windows) mas **PoC falhou aqui**; sem paridade comprovada | **Comprovado** pelo projeto em produção (chrome110) [relato do projeto; não reexecutado por mim]. curl_cffi tem 47 perfis, ativo [V] |
| Rodar o MESMO código no celular | **Sim para parsing/spec/pipeline** (WebView) | Não (sem runtime Python prático no celular) [NV] |
| Anti-bot no celular | Depende do HTTP nativo/WebView [NV]; PoC-3 | N/A |
| Um só repositório/linguagem (server+CLI+app) | Sim | Não (app teria outra stack) |
| Ecossistema de scraping | Crawlee/Playwright/impit fortes | Scrapy/curl_cffi/Playwright também |
| Risco de manutenção | Dependência de binários nativos (impit/better-sqlite3) por plataforma | Menor para o fetch |
| Custo de reescrita | Médio: motor é pequeno (adaptive_scraper ~115 linhas, localizacao com regex) | Zero |
| Testabilidade | vitest + golden files | pytest já existe |
| Licença | impit Apache-2.0; evitar CycleTLS (GPL-3.0) | curl_cffi MIT |

Riscos principais: (1) anti-bot da OLX pode mudar a qualquer momento; (2) Cloudflare pode bloquear por IP independentemente do fingerprint; (3) conformidade com robots/ToS; (4) divergência de comportamento TLS entre Node e celular.

**Recomendação clara e condicional:**
- **Adotar TS para o motor e a spec** (decisão independente da PoC-1): ganho de portabilidade com custo baixo.
- **Escolha do Fetcher de servidor, conforme PoC-1**:
  - Se `impit` passa no A/B (≥ 8/10, e igual ao curl_cffi): tudo em TS (servidor + CLI).
  - Se curl_cffi passa e impit/impers falham: manter um **sidecar Python mínimo** (processo `curl_cffi` exposto como `Fetcher` via HTTP local ou stdio JSONL) e o resto em TS; reavaliar impit a cada release.
  - Se ambos falham (bloqueio é de IP): o problema não é de linguagem; usar IP residencial/celular, reduzir frequência, ou `BrowserFetcher` (Playwright) e/ou aceitar a fonte como "melhor esforço".
- **Celular**: só prometer "busca sob demanda" se PoC-3 passar; monitoramento e push ficam no servidor.

### O que NÃO consegui verificar
- Se o bloqueio da minha requisição foi do IP, do perfil do impit ou da Cloudflare mais restritiva (sem A/B com curl_cffi).
- Se a página de busca da OLX Imóveis hoje traz `__NEXT_DATA__`, flight RSC ou ambos (não obtive HTML; baseio-me no `localizacao.py` do Busca-rodas).
- Termos de Uso da OLX (403), página oficial BGTaskScheduler da Apple (só título), tamanho dos browsers do Playwright, desempenho comparativo de parsers, compatibilidade de cheerio/node-html-parser em RN/Hermes, bibliotecas nativas e CORS no HTTP nativo do Capacitor, JA3/JA4 do HTTP nativo Android/iOS, repositório e maturidade do `impers`, datas de commit recentes (GitHub não exibiu), licença/Node mínimo do web-push, versões de p-limit/pnpm.

---

## 7. Plano de prova de conceito

Regras: no máximo requisições espaçadas (≥ 5 s), caminho sem query (compatível com robots), sempre salvar a resposta em fixture para reuso offline.

| PoC | Passos | Critério de aceite |
|---|---|---|
| **PoC-0** (feito) | `impit@0.14.9` chrome, 1 req à listagem de aluguel SP | **Resultado: 403 Cloudflare.** Registrado como baseline negativo |
| **PoC-1 — Fetch OLX Imóveis no Node** | (1) Mesmo URL com curl_cffi chrome110 e com impit nas mesmas condições; (2) variar versão de perfil do impit; (3) se falhar, tentar impers e curl-impersonate via binding; (4) repetir 10x em 2 dias | ≥ 8/10 com HTTP 200 e HTML que contém `self.__next_f.push` e `"ads":[`; relatório A/B; se só curl_cffi passa, decisão = sidecar |
| **PoC-2 — Extrair anúncios do payload** | Usar fixture salva (do curl_cffi, se necessário): extractor `next_flight` e `next_data` em TS (algoritmo 2.3), saída JSONL | Mesmo nº de anúncios e mesmos campos (id, preço, localização, URL) que o `localizacao.py` na mesma fixture (golden de ≥ 3 páginas); falha de formato gera log e fallback CSS |
| **PoC-3 — Mesmo Fetcher no Capacitor Android** | App mínimo com `Fetcher` Capacitor (`CapacitorHttp.get`), mesmo `engine` empacotado; testar em aparelho real (Wi-Fi e 4G) e, se falhar, WebView oculto | 200 + payload parseado no aparelho em ≥ 8/10 tentativas; medir tempo e bateria de 10 execuções; Background Runner: 1 execução agendada < 30 s no Android real |
| **PoC-4 — Spec declarativa mínima via CLI** | `olx-imoveis.json` validada com zod; `scraper run olx-imoveis --fixture x.html` e `--live` emitem JSONL; teste vitest com golden | Spec inválida falha com mensagem clara; fixture gera JSONL idêntico ao golden; mesma spec roda sem alteração em PoC-1/2/3 |

Ordem sugerida: PoC-1 e PoC-2 em paralelo (PoC-2 usa fixture), depois PoC-4, por fim PoC-3.

---

## 8. Fontes consultadas (todas acessadas em 2026-12-03)

Páginas e respostas realmente abertas:

| # | URL | Título / conteúdo | Observação |
|---|---|---|---|
| 1 | https://www.olx.com.br/robots.txt | robots.txt da OLX | WebFetch deu 403; obtido com `curl` (HTTP 200) |
| 2 | https://www.olx.com.br/imoveis/aluguel/estado-sp/sao-paulo-e-regiao | Listagem de aluguel (SP) | **Única requisição de teste à OLX**, via impit: HTTP 403 Cloudflare; HTML não utilizável |
| 3 | https://www.olx.com.br/content/termos-de-uso | Termos de Uso da OLX | 403 — não verificado |
| 4 | https://github.com/lexiforest/curl_cffi | lexiforest/curl_cffi | |
| 5 | https://github.com/lexiforest/curl_cffi/releases | Releases | v0.17.1b1, v0.17.0 |
| 6 | https://github.com/lexiforest/curl-impersonate | lexiforest/curl-impersonate | |
| 7 | https://github.com/Danny-Dasilva/CycleTLS | CycleTLS | |
| 8 | https://github.com/Danny-Dasilva/CycleTLS/releases | Releases | vazia |
| 9 | https://github.com/apify/got-scraping | got-scraping | EOL, recomenda impit |
| 10 | https://github.com/apify/impit | apify/impit | |
| 11 | https://apify.github.io/impit/js | impit para JavaScript | |
| 12 | https://www.npmjs.com/package/impit | npm impit | 403 (versão obtida pelo registro, #14) |
| 13 | https://crawlee.dev/js/docs/guides/impit-http-client | Impit HTTP Client (Crawlee) | |
| 14 | https://registry.npmjs.org/<pacote> | Metadados npm (versão `latest` e data) de: impit, impers, node-curl-impersonate, node-libcurl-ja3, node-libcurl-impersonate, cycletls, got-scraping, header-generator, cheerio, linkedom, jsdom, node-html-parser, parse5, htmlparser2, jsonpath-plus, jmespath, zod, ajv, typebox, p-retry, p-queue, bottleneck, pino, vitest, commander, citty, crawlee, playwright, puppeteer, better-sqlite3, drizzle-orm, croner, node-cron, bullmq, web-push, @capacitor/core, @capacitor/background-runner, @capacitor-community/sqlite, @capacitor-community/http, expo, expo-sqlite, expo-background-task, expo-background-fetch, turbo, undici | Datas = publicação da versão `latest` |
| 15 | https://github.com/andrewmackrodt/node-libcurl-ja3 | node-libcurl-ja3 | Linux/mac apenas |
| 16 | https://github.com/tocha688/impers | (tentativa de abrir "impers") | 404 — não verificado |
| 17 | https://developers.cloudflare.com/bots/concepts/ja3-ja4-fingerprint/ | JA3/JA4 fingerprint (Cloudflare) | |
| 18 | https://cheerio.js.org/docs/intro (-> http://cheerio.js.org/docs/intro/) | Cheerio — Introduction | Node ≥ 22.19 |
| 19 | https://playwright.dev/docs/intro | Playwright — Installation | |
| 20 | https://crawlee.dev/js/docs/introduction | Crawlee — Introduction | |
| 21 | https://developer.mozilla.org/en-US/docs/Web/HTTP/Guides/CORS | CORS (MDN) | no-cors/opaque: não coberto pela página |
| 22 | https://capacitorjs.com/docs/apis/http | Capacitor Http | |
| 23 | https://capacitorjs.com/docs/apis/background-runner | Capacitor Background Runner | |
| 24 | https://capacitorjs.com/docs/android | Capacitor — Android | |
| 25 | https://developer.android.com/develop/background-work/background-tasks/persistent/getting-started/define-work | WorkManager — define work | mínimo 15 min |
| 26 | https://developer.android.com/training/monitoring-device-state/doze-standby | Doze e App Standby | |
| 27 | https://developer.apple.com/documentation/backgroundtasks/bgtaskscheduler | BGTaskScheduler | Só título devolvido — conteúdo **não verificado** |
| 28 | https://docs.expo.dev/versions/latest/sdk/background-task/ | Expo BackgroundTask | |
| 29 | https://reactnative.dev/docs/network | Networking (React Native) | |
| 30 | https://gist.github.com/0xdevalias/ac465fb2f7e6fded183c2a4273d21e61 | Notes on RSC wire format / `__next_f` | Cobertura parcial |
| 31 | https://github.com/web-push-libs/web-push | web-push | |
| 32 | Busca web: "impit npm apify impersonate...", "curl-impersonate Node.js binding...", "Next.js self.__next_f.push flight data format..." | Resultados de busca (não abertos individualmente, exceto os listados acima) | Usados só para descobrir candidatos; afirmações dependentes marcadas [NV] |
| 33 | Arquivos locais (somente leitura): `Busca-rodas\...\Scraper\engines\adaptive_scraper.py`, `config\site_patterns.json`, `localizacao.py` | Código de referência | |

Nota sobre a requisição de teste: foi feita **uma** única requisição à página de listagem da OLX (item 2), sem query string. O robots.txt foi lido separadamente (item 1). Nenhum scraping em massa. Pacote `impit` foi instalado **localmente** em pasta temporária do scratchpad (nada global).
