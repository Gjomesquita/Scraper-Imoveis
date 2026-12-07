# Estudo S2: espaçamento dinâmico (D16) e tratamento de falhas do motor

Data: 2026-12-04. Escopo: M7, M9, M14 e M15 do PRD. Nenhuma requisição foi feita à OLX nem a outro site alvo de scraping; a pesquisa web se limitou a documentação geral (seção 12). Marcação: **[V]** verificado (arquivo lido, teste rodado ou página aberta), **[NV]** não verificado, **[Decisão]** recomendação minha, **[Confirmar]** precisa do aval do usuário.

## 1. Resumo e decisões recomendadas

| # | Recomendação | Status |
| --- | --- | --- |
| S2-1 | Toda requisição passa por uma única fachada (`Guard`) que faz, nesta ordem: checar disjuntor, checar orçamento, esperar a vez do domínio (`Pacer`), buscar, classificar, atualizar pacer e disjuntor, decidir retry | [Decisão] |
| S2-2 | Taxonomia fechada de 8 tipos de falha mais o sinal de lentidão (seção 3). **403 e 200 com página de bloqueio nunca são retentados**; 429 só com `Retry-After` curto; rede e 5xx têm 2 retries com backoff de jitter total | [Confirmar] valores |
| S2-3 | Espaçamento por **domínio**, concorrência 1 por domínio: atraso mínimo 7 s mais jitter de 0 a 4 s (a faixa 7 a 11 s que passou 9 de 9 nas PoCs), multiplicador x2 após 429/403, x1,5 após lentidão ou 5xx, decaimento x0,8 por sucesso após 2 sucessos seguidos | [Confirmar] valores iniciais |
| S2-4 | Disjuntor **por fonte**, limites por tipo (403: 2 seguidos; 429: 3; rede: 5), pausa inicial de 30 min, dobrando até 6 h, uma sonda na meia-abertura. Estado persistido em SQLite na plataforma; o motor só conhece um `HealthStore` (memória por padrão) | [Confirmar] |
| S2-5 | "Zero resultados" só é legítimo se o próprio payload disser `totalOfAds == 0` (campo presente nas 5 fixtures em que procurei [V]; as outras 4 não foram abertas). Vazio com total > 0, array ausente, ou proporção de itens válidos abaixo de 50% é erro e nunca vira lista vazia | [Decisão] |
| S2-6 | Execução com falha ou parcial **nunca** pode ser usada pela plataforma para marcar anúncios como "sumidos" (ponto para o S3) | [Decisão] |
| S2-7 | Campos novos na spec: `fetch.rate_limit`, `fetch.retry`, `fetch.breaker`, `fetch.guards`, `expect` (seção 7). Defaults no motor; a spec só sobrescreve | [Decisão] |
| S2-8 | Código de saída da CLI: 0 sucesso (inclui zero verificado), 1 parcial ou degradado, 2 falha sem dado utilizável ou disjuntor aberto | [Confirmar] |
| S2-9 | `robots_policy: strict` busca o robots.txt (cache de até 24 h) e respeita `Disallow` e `Crawl-delay`; `ignore` **não busca** o robots.txt, registra a escolha no log e usa só o espaçamento da spec | [Confirmar] |
| S2-10 | Push ao usuário só na transição para disjuntor aberto (uma vez), com botão de reabrir manualmente na tela; hoje o Busca-rodas decide "falha sem push" (B-026) | [Confirmar] |

## 2. O que existe hoje e o que as PoCs medem

### 2.1 Busca-rodas (referência, só leitura) [V]

| Comportamento em `engines/adaptive_scraper.py` e `scheduler.py` | Consequência |
| --- | --- |
| `requests.get(...)` síncrono dentro de `async def` | Bloqueia o loop; o espaçamento `asyncio.sleep(random.uniform(2, 5))` não protege o resto do servidor |
| Status diferente de 200: `print` e `return []` | **403 e 429 viram lista vazia** |
| `except Exception`: `print` e `return []` | Timeout e erro de rede viram lista vazia |
| `scheduler.executar_monitoramento` só conta falha quando `_scrape` **lança** | Como o motor nunca lança, a execução é registrada com `ok=True` e `registrar_verificacao([])` |
| Lock por fonte (`FonteLocks`, B-027) serializa execuções da mesma fonte | Bom; mas o espaçamento é por requisição dentro de uma execução, não entre execuções seguidas |
| Sem retry, sem `Retry-After`, sem disjuntor, sem orçamento | Um bloqueio continua sendo tentado a cada ciclo do cron (`*/30` por exemplo) |

O efeito de `registrar_verificacao([])` sobre anúncios já vistos (marcá-los como sumidos?) **não foi lido** [NV]; seja qual for, o desenho novo trata isso como proibido (S2-6).

### 2.2 Dados observados nas PoCs [V]

| Fonte | Observação |
| --- | --- |
| `poc1/fixtures/report.json`, 4 requisições | Todas HTTP 200, `cloudflare_block: false`, tamanhos de 1,00 a 1,01 M caracteres. **Não há tempo de resposta no report** |
| `poc3/fixtures/report.json`, 5 requisições | Todas HTTP 200, sem bloqueio, `final_url` sempre diferente da pedida: `.../estado-sp/sao-paulo-e-regiao` virou `.../estado-sp`. **Redirecionamento esperado**, logo "redirect" não pode ser sinal de falha por si só |
| Espaçamento usado | `random.uniform(7, 11)` entre requisições nas duas PoCs (`poc1.py`, `poc3.py`); timeout 30 s |
| Tempos (derivados) | Os `mtime` das fixtures da PoC-3 estão a 8,35 / 9,61 / 9,11 / 9,58 s entre si (23:04:40,08 a 23:05:16,73). Cada intervalo = sleep (mínimo 7 s) + latência da requisição seguinte, então **a latência ficou em no máximo 1,4 / 2,6 / 2,1 / 2,6 s**. Os `mtime` da PoC-1 não servem: os 4 arquivos têm carimbo em 0,6 s (cópia posterior). Inferência assumindo que o `mtime` de PoC-3 é o da gravação original |
| Tamanho real | HTML de 994.713 a 1.062.097 bytes; o `bytes` dos reports é contagem de caracteres |
| Itens por página | 57 brutos, 50 válidos (7 slots de publicidade sem `listId`); razão válidos/brutos = 0,88 nas 9 páginas (os números vêm do `00-decisoes.md`; conferi 50 ids válidos nas saídas) |
| `totalOfAds` no payload | Presente em A, C, D, venda geral e venda casas (valores 358.130, 146.291, 358.103, 2.564.050, 1.056.491). Confirmado por busca textual nas fixtures; não abri as outras 4 |
| Páginas 1 e 2 (PoC-1) | 2 ids em comum entre A e D nas saídas da PoC-2 (o registro fala em 3); páginas A e B idênticas |
| **Caso de falha silenciosa já ocorrido** | `venda_terrenos`: HTTP 200, `final_url` com `/terrenos/`, mas os 50 ids são **idênticos, na mesma ordem, aos de `venda_geral`** (conferido). Nenhum critério de status, tamanho ou container detectaria; só a comparação entre buscas da mesma execução |
| PoC-0 (`impit`) | 1 requisição, HTTP 403 com página de bloqueio da Cloudflare (`01-estudo`). É o único 403 observado |

**Limite central:** nunca vimos um 429 nem um 403 do `curl_cffi`; são 9 requisições bem-sucedidas em um dia. Nenhum limite abaixo é empírico da OLX. Os valores iniciais são conservadores e a seção 8 diz como medir e recalibrar.

## 3. Taxonomia de falhas e classificação

O classificador roda sobre a resposta bruta (status, cabeçalhos, tamanho, URL final, trecho do corpo) e devolve um `Kind`. A verificação de conteúdo (itens, total) é uma segunda etapa (seção 6), porque depende do extrator.

| Kind | Como é detectado | Retentável? | Efeito no pacer | Conta no disjuntor |
| --- | --- | --- | --- | --- |
| `network` | Exceção do cliente: timeout, DNS, conexão, TLS. A hierarquia de exceções do `curl_cffi` **não foi verificada** [NV]; o adaptador do Fetcher deve converter qualquer erro do cliente em `NetworkError` | Sim, 2 vezes, backoff de jitter total | Nenhum | Sim, limite 5 |
| `rate_limited` | HTTP 429 (RFC 6585 [V]); lê `Retry-After` | Sim, 2 vezes, **somente** se a espera for até `max_wait_in_run_s` (120 s); acima disso aborta a execução e guarda a pausa | x2 | Sim, limite 3 |
| `blocked` | HTTP 403; ou qualquer resposta com marcador da spec (`you have been blocked`, `cf-error`, `Attention Required`, os mesmos regex da PoC-1) mesmo com status 200 | **Não.** RFC 9110 diz que o cliente não deve repetir automaticamente um 403 com as mesmas credenciais [V]; aqui não há credencial, e repetir contra um bloqueio de Cloudflare tende a agravá-lo [Decisão, NV quanto ao mecanismo] | x2 | Sim, limite 2 |
| `server_error` | HTTP 5xx (inclui 502/503/504); lê `Retry-After` em 503 | Sim, 2 vezes | x1,5 | Sim, limite 4 |
| `client_error` | Outros 4xx (404, 410, 400) | Não | Nenhum | **Não** (erro de configuração da URL, aparece como erro de spec/params) |
| `unexpected_redirect` | URL final em host fora de `allowed_hosts` ou caminho fora de `allowed_path_prefixes` (por exemplo página de login ou captcha). O redirect `sao-paulo-e-regiao` para `estado-sp` é aceito por estar dentro do prefixo `/imoveis/` | Não | x2 | Sim, limite 2 |
| `payload_missing` | HTTP 200 mas corpo abaixo de `min_bytes`, ou container esperado ausente (sem `self.__next_f`, sem a chave `ads`) | Sim, 1 vez (pode ser resposta truncada); 2ª ocorrência é falha | Nenhum | Sim, limite 3 |
| `layout_broken` | Container presente e vazio com `totalOfAds` > 0; ou proporção de itens válidos abaixo de `min_valid_ratio` (seção 6) | **Não** (determinístico: o mesmo HTML volta) | Nenhum | Sim, limite 2, com pausa longa e aviso "ajustar a spec" |
| resposta lenta | Não é falha: 200 com `elapsed_s` acima de `slow_after_s` | Não | x1,5 | Não |

Pontos de desenho:

- **429 e 403 podem se misturar.** A página da Cloudflare sobre o erro 1015 (limite de taxa) não informa o status HTTP que ele devolve [V]; por isso o classificador trata 429 e 403 com marcador, e não presume que limite de taxa sempre vem como 429.
- **Corpo é lido só até 200 KB para procurar marcadores**, para não varrer 1 MB por requisição à toa [Decisão].
- A **ordem** da classificação importa: marcador de bloqueio primeiro (vale mesmo com 200), depois 429, 403, 5xx, outros 4xx, redirect, tamanho.
- O Busca-rodas descartava a distinção e devolvia `[]`; aqui `FetchResult.ok = False` com `kind` obrigatório, e o chamador não consegue transformá-lo em lista vazia sem escolher explicitamente.

## 4. Espaçamento por domínio

### 4.1 Modelo

Um `Pacer` por **domínio** (host registrável derivado da `base_url`), não por fonte: duas fontes no mesmo domínio disputam o mesmo orçamento de gentileza, e vale o `min_delay_s` mais conservador entre elas. Concorrência 1 por domínio (`asyncio.Lock` dentro do `slot()`), o que também dá a ordenação entre execuções diferentes.

Cálculo, depois de cada resposta:

```
delay = min( (min_delay_s + U(0, jitter_s)) * multiplicador , max_delay_s )
proxima_permitida = agora + max(delay, retry_after, backoff)
```

| Evento | Multiplicador | Observação |
| --- | --- | --- |
| 429 ou 403/bloqueio | x `on_throttle` (2,0), teto `max_multiplier` (8) | zera a sequência de sucessos |
| 5xx ou resposta mais lenta que `slow_after_s` (8 s) | x `on_slow` (1,5) | idem |
| Sucesso | após `decay_after` (2) sucessos seguidos, x `decay` (0,8), piso 1,0 | de 2,0 a 1,0 leva 5 sucessos seguidos (o 2º inicia o decaimento: 1,6; 1,28; 1,02; 1,0) |
| Rede / `payload_missing` | inalterado | não indicam pressão do servidor |

Com os valores iniciais, a faixa normal é 7 a 11 s (a validada nas PoCs), um 429 leva a 14 a 22 s, dois seguidos a 28 a 44 s, e no multiplicador máximo (8) a 56 a 88 s. O teto `max_delay_s` (120 s) só impede configuração absurda.

### 4.2 `Retry-After`

Dois formatos: número inteiro de segundos, ou data HTTP; vale para 429, 503 e redirecionamentos [V, MDN]. A gramática exata da RFC 9110 (seção 10.2.3) não foi lida diretamente [NV]; usei a MDN.

Regras do parser (testadas, seção 9.3): inteiro vira segundos; data vira `data - agora` (negativo vira 0); valor inválido é ignorado; teto de 6 h. Depois:

- Se `Retry-After` <= `max_wait_in_run_s` (120 s): o próprio `Pacer` dorme até lá antes da próxima tentativa (entra no `max(...)` acima) e a execução continua dentro do lock da fonte.
- Se for maior: **não espera dentro da execução**. A execução termina como falha `rate_limited`, a pausa fica gravada (`next_at` do pacer e piso de `open_until` do disjuntor) e o scheduler segue com o resto. Isso evita segurar o lock da fonte por minutos ou horas, que no Busca-rodas bloquearia os outros monitoramentos da mesma fonte (B-027).
- Sem o cabeçalho, usa o backoff.
- Para data HTTP, o ideal é comparar com o cabeçalho `Date` da própria resposta, que elimina o desvio de relógio local [Decisão]; o esboço usa o relógio local por simplicidade.

### 4.3 Backoff de retry

Jitter total: `espera = U(0, min(cap, base * 2^(tentativa-1)))`, com base 5 s e teto 60 s. O artigo da AWS compara três variantes e recomenda jitter na espera; o trecho que consegui ler foi um resumo de busca, não o corpo do artigo, então as fórmulas são [NV] contra o original, e a escolha por jitter total é minha [Decisão]. A espera real é `max(backoff, delay do pacer)`, nunca soma, para não dobrar o atraso.

### 4.4 Orçamento de requisições

| Orçamento | Valor inicial | Por quê |
| --- | --- | --- |
| `max_requests_per_run` | 12 | Uma execução típica é buscas x `max_pages` (por exemplo 1 x 3 = 3). 12 deixa folga para 2 buscas de 3 páginas mais retries; exceder lança `BudgetExceeded` e a execução termina como parcial |
| `max_requests_per_hour` (por domínio, contado em SQLite) | 90 | Cenário: 5 monitoramentos de 3 páginas a cada 30 min = 30/h; 90 é 3 vezes isso. A 9 s médios o teto físico seria ~400/h, então o orçamento, não o espaçamento, é o limite de volume. Estourar vira `skipped_budget` (não conta no disjuntor) |
| `max_run_s` | 300 | Execução típica: 3 requisições x ~9 s = ~27 s. Pior caso com retries e backoff passa de 2 min; 300 s é o corte para não segurar o lock da fonte |

Validação na carga da spec: avisar se `buscas x max_pages` (aproximado pela vertical) passa de 75% de `max_requests_per_run`.

### 4.5 Interação com paginação e com o lock do scheduler

- **Paginação:** buscar a página 1, aplicar o veredito (seção 6) e só então a página N+1. Qualquer falha na página N >= 2 encerra a paginação e devolve o que já foi extraído como **parcial** (`partial: true`). Páginas já obtidas não são descartadas, mas a execução não pode ser usada para inferir remoções.
- **`max_pages`** limita páginas; o orçamento limita requisições totais; o que bater primeiro encerra (registrado em `stop_reason`: `max_pages`, `end_of_results`, `budget`, `breaker`, `error`).
- **robots estrito:** a paginação da OLX usa `o=`, que o robots.txt dela bloqueia (`01-estudo`, seção 2.0 [V no estudo]); com `strict` a paginação fica desativada com aviso, o que reduz o consumo.
- **Lock por fonte (B-027):** continua em `platform/scheduler`. Ordem: (1) checar disjuntor antes de pegar o lock (execução abortada sem custo, `skipped_breaker`), (2) pegar o lock, (3) rechecar disjuntor, (4) rodar. O espaçamento é do domínio e **persiste entre execuções**: a primeira requisição de uma execução esperará o que faltar desde a última do domínio, que era o buraco do Busca-rodas (delay só dentro da execução). Vários monitoramentos disparando no mesmo minuto (`CronTrigger(minute=0)`) viram fila natural: 5 x 3 requisições x 9 s = ~2,3 min.
- **Mais de um processo** (CLI manual enquanto o servidor roda) **não é coordenado** no MVP: o `Pacer` é em memória por processo [Decisão]. Se isso incomodar, a alternativa é `next_at` em SQLite com `BEGIN IMMEDIATE`; custa complexidade e foge da independência de banco do núcleo (M13).

## 5. Disjuntor por fonte

### 5.1 Estados e transições

Os três estados são os do padrão clássico: fechado, aberto e meia-aberto (Fowler e Azure Architecture Center, [V]); a Azure acrescenta contador de falhas por janela, retry combinado com disjuntor e "accelerated circuit breaking" quando a resposta traz `Retry-After` [V].

```
FECHADO --(limite de falhas seguidas do mesmo tipo)--> ABERTO
ABERTO  --(open_until alcançado)-----------------------> MEIA-ABERTO (1 sonda)
MEIA-ABERTO --(sonda ok)--> FECHADO (zera tudo)
MEIA-ABERTO --(sonda falha)--> ABERTO (pausa dobrada)
qualquer sucesso em FECHADO: zera os contadores
```

| Parâmetro | Valor inicial | Justificativa |
| --- | --- | --- |
| Limite `blocked` | 2 seguidos | Um 403 pode ser acidente; dois são bloqueio. Como o 403 não é retentado, cada execução gasta 1 requisição; com cron de 30 min o disjuntor abre em ~1 h. Sem disjuntor, o Busca-rodas teria insistido para sempre |
| Limite `rate_limited` | 3 | Já há 2 retries com `Retry-After` dentro da execução; 3 execuções seguidas limitadas indicam que o ritmo está alto demais |
| Limite `network` | 5 | Queda de internet em casa é comum e curta; evita abrir à toa |
| Limite `server_error` | 4 | 5xx costuma ser transitório do lado do site |
| Limite `layout_broken`, `unexpected_redirect` | 2 | Determinísticos; confirmar uma vez basta |
| `payload_missing` | 3 | |
| Pausa inicial | 30 min | Um ciclo do cron de 30 min; a primeira meia-abertura é a execução seguinte |
| Crescimento | x2 por abertura consecutiva (`trips`), teto 6 h | O Azure sugere tempo de pausa crescente [V]; o teto evita pausa de dias sem ninguém olhar |
| Piso da pausa | `Retry-After` quando houver | "Accelerated circuit breaking" [V Azure] |
| Sonda | 1 requisição (a página 1 da próxima execução) | Meia-abertura limitada protege a fonte em recuperação [V Azure]; uma sonda basta porque cada sonda custa uma requisição real |

Falhas do tipo `client_error` e orçamento esgotado **não** contam.

### 5.2 Onde guardar

| Opção | Prós | Contras | Recomendação |
| --- | --- | --- | --- |
| Memória do processo | Simples; núcleo independente de banco (M13) | Reiniciar o servidor "esquece" o bloqueio e volta a bater na fonte; a CLI isolada nunca acumula histórico | Padrão do núcleo (`MemoryHealthStore`), usado em CLI e testes |
| SQLite na plataforma | Sobrevive a reinício; a UI lê direto; D12 já adotou SQLite | Acoplamento só na plataforma | **Recomendado** para o servidor: implementação de `HealthStore` em `platform/` |
| Arquivo JSON (`--state-file`) para a CLI | Dá memória à CLI standalone | Mais uma opção | [Confirmar] se vale no MVP |

Tabelas propostas (migração numerada, D15; tempos em epoch UTC):

```sql
CREATE TABLE source_health (
  source        TEXT PRIMARY KEY,
  state         TEXT NOT NULL DEFAULT 'closed',      -- closed|open|half_open
  failures_json TEXT NOT NULL DEFAULT '{}',          -- {"blocked": 1}
  trips         INTEGER NOT NULL DEFAULT 0,
  open_until    REAL,
  last_kind     TEXT,
  last_ok_at    REAL,
  last_fail_at  REAL,
  updated_at    REAL NOT NULL
);
CREATE TABLE domain_pacing (
  domain     TEXT PRIMARY KEY,
  multiplier REAL NOT NULL DEFAULT 1.0,
  next_at    REAL,
  ok_streak  INTEGER NOT NULL DEFAULT 0,
  updated_at REAL NOT NULL
);
CREATE TABLE request_log (                           -- insumo da calibração; reter 30 dias
  id INTEGER PRIMARY KEY, ts REAL NOT NULL, source TEXT NOT NULL, domain TEXT NOT NULL,
  status INTEGER, kind TEXT NOT NULL, elapsed_ms INTEGER, bytes INTEGER,
  attempt INTEGER NOT NULL, waited_s REAL, multiplier REAL
);
```

Persistir `multiplier` e `next_at` importa: reiniciar o servidor logo depois de um 429 não pode esquecer o `Retry-After`. Relógio de parede (epoch) em vez de monotônico porque o estado atravessa reinícios; saltos de relógio de minutos não importam nessas escalas.

### 5.3 Como o usuário vê

- **Estatísticas por execução (M9):** acrescentar ao objeto de estatísticas: `outcome` (`ok`, `ok_empty_verified`, `partial`, `failed`, `skipped_breaker`, `skipped_budget`), `failure_kinds` (contagem por `Kind`), `requests` (lista com status, `elapsed_ms`, bytes, `kind`, tentativa, espera), `stop_reason`, `breaker` (`state`, `open_until`, `trips`), `pacer` (`multiplier`), `budget` (usado e limite), `robots_policy`. Exemplo:

```json
{"source":"olx-imoveis","outcome":"failed","stop_reason":"error",
 "pages":1,"items_raw":0,"items_valid":0,"discarded":{"missing_required":0},
 "failure_kinds":{"blocked":1},
 "requests":[{"status":403,"kind":"blocked","elapsed_ms":640,"attempt":1,"waited_s":8.2}],
 "breaker":{"state":"closed","consecutive":{"blocked":1},"open_until":null},
 "pacer":{"multiplier":2.0},"budget":{"used":1,"limit":12},"robots_policy":"ignore"}
```

- **Tela:** selo por fonte (verde ok; amarelo parcial, degradado ou multiplicador acima de 1; vermelho aberto), mensagem "pausada até 14:30 por 2 bloqueios seguidos (403)" e botão "tentar agora" (reabertura manual, recomendada por Fowler e Azure quando a recuperação é imprevisível [V]); lista de monitoramentos mostra "última execução: falhou" em vez de "0 novidades".
- **Notificação:** um push na transição para aberto, e outro ao fechar de novo; nunca um por execução [Confirmar, muda a regra B-026 do Busca-rodas].
- **CLI (M12):**

| Código | Quando |
| --- | --- |
| 0 | `ok` ou `ok_empty_verified` (zero legítimo comprovado por `totalOfAds == 0`) |
| 1 | `partial`: há itens, mas houve erro em página posterior, orçamento atingido, aviso `below_min` ou conjunto idêntico a outra busca |
| 2 | `failed`, `skipped_breaker`, spec inválida ou nenhum dado utilizável |

[Confirmar]: o PRD só diz "0, 1 ou 2" sem definir; esta é a minha proposta. Não verifiquei convenções de bibliotecas de CLI para o código 2; a proposta é coerente com o costume de reservar 2 para erro de uso, pois spec inválida também sai 2.

## 6. Zero resultados legítimo versus falha silenciosa

Regra geral: **vazio nunca é presumido legítimo**. É legítimo só quando o payload confirma.

| Situação | Veredito | Observação |
| --- | --- | --- |
| Chave `ads` ausente ou payload `self.__next_f` ausente | `payload_missing` (retenta 1x) | Típico de página de desafio com HTTP 200 |
| `ads` presente com 0 itens e `totalOfAds == 0` na página 1 | `legit_empty` (código 0) | Busca realmente sem anúncios; o campo existe nas fixtures [V] |
| `ads` com 0 itens e `totalOfAds > 0` | `layout_broken` | O container veio vazio mas o site diz que há anúncios |
| `ads` com 0 itens e sem `totalOfAds` legível | `layout_broken` (não há como confirmar) | Escolha conservadora |
| Página N >= 2 vazia com `(N-1) * page_size >= totalOfAds` | `end_of_results` | Fim legítimo da paginação; `page_size = 50` observado nas 9 páginas |
| Página N >= 2 vazia sem essa condição | `layout_broken` | |
| Itens brutos > 0 mas válidos/brutos < `min_valid_ratio` (0,5) | `layout_broken` | Campo obrigatório renomeado. Hoje 0,88 (50 de 57) |
| Página 1 com menos de `min_items` (20) válidos e total >= 20 | `below_min` (aviso, código 1) | Não derruba, não abre disjuntor |
| Duas buscas da mesma execução com os mesmos ids (caso `venda_terrenos`) | `identical_result_set` (aviso, código 1) | Detecta rota que cai na busca geral |
| Página 2 com sobreposição de ids com a 1 acima de 80% | aviso `pagination_ignored` | Hoje A e D sobrepõem 2 de 50 [V] |
| Execução com menos de `min_history_ratio` (0,3) da mediana das últimas 5 execuções da mesma busca | aviso `drop_vs_history` | **Feito pela plataforma** (o motor é sem estado, M13); guarda de apoio para fontes sem `total_path` |

Critérios por camada:

1. **Pontual, no motor:** tamanho mínimo do corpo (`min_bytes`; as fixtures reais têm 0,99 a 1,06 MB, então 200 KB é folga grande e pega páginas de desafio, cujo tamanho não foi medido [NV]); container; `total_path`; razão de válidos.
2. **Entre buscas da mesma execução, no motor:** conjuntos idênticos, sobreposição suspeita.
3. **Histórico, na plataforma:** mediana das últimas execuções; abre alerta, nunca altera dados.

Limitação honesta: `totalOfAds` é um campo interno do payload da OLX; pode mudar de nome ou desaparecer, e então o vazio com a spec antiga cai em `layout_broken`, que é o lado seguro. O que acontece quando a OLX **realmente** devolve zero resultados (que forma o payload tem, se `totalOfAds` vem 0 ou se a página muda de formato) **não foi observado**: nenhuma das 9 fixtures é vazia [NV]. Pedir uma busca vazia deliberada (por exemplo preço mínimo absurdo) é uma requisição nova e fica para uma rodada autorizada futura.

Para o produto de imóveis, `legit_empty` só faz sentido na busca do usuário por filtros muito estreitos; como o filtro de cidade e bairro é aplicado **depois** da extração (D20), o zero depois do filtro **não** é falha: o veredito vale para o resultado bruto da fonte, e o filtro posterior só reduz itens.

## 7. Campos propostos na spec YAML

Os defaults moram no motor (Pydantic); a spec da fonte só escreve o que difere. Validação Pydantic: `min_delay_s >= 1`, `max_delay_s >= min_delay_s`, fatores > 1 (`decay` entre 0 e 1), limites inteiros >= 1.

```yaml
source: olx-imoveis
robots_policy: ignore            # M14; padrão strict. Registrado no log a cada execução

fetch:
  impersonate: chrome110
  timeout_s: 30                  # float; o formato em tupla do curl_cffi não tem semântica documentada [NV]
  rate_limit:                    # por domínio; se 2 fontes compartilham o domínio, vale o maior min_delay_s
    min_delay_s: 7               # faixa 7 a 11 s validada nas PoCs (9 de 9 HTTP 200)
    jitter_s: 4
    max_delay_s: 120
    on_throttle: 2.0             # x após 429 / 403
    on_slow: 1.5                 # x após lentidão ou 5xx
    slow_after_s: 8              # ~3x o pior caso observado (<= 2,6 s)
    max_multiplier: 8
    decay: 0.8
    decay_after: 2
    max_requests_per_run: 12
    max_requests_per_hour: 90
    max_run_s: 300
  retry:
    retries: { network: 2, rate_limited: 2, server_error: 2, payload_missing: 1 }   # blocked e layout_broken: sempre 0
    backoff_base_s: 5
    backoff_cap_s: 60
    max_wait_in_run_s: 120       # Retry-After maior que isso: não espera, aborta e guarda a pausa
  breaker:
    thresholds: { blocked: 2, rate_limited: 3, network: 5, server_error: 4,
                  layout_broken: 2, unexpected_redirect: 2, payload_missing: 3 }
    open_base_s: 1800
    open_cap_s: 21600
    probe_requests: 1
  guards:
    block_markers: ["you have been blocked", "cf-error", "Attention Required"]  # mesmos regex da PoC-1
    allowed_hosts: ["www.olx.com.br"]
    allowed_path_prefixes: ["/imoveis/"]     # aceita o redirect sao-paulo-e-regiao -> estado-sp
    min_bytes: 200000

expect:
  total_path: totalOfAds         # caminho no payload; opcional
  page_size: 50
  min_items: 20                  # página 1
  min_valid_ratio: 0.5
  on_empty: error_unless_total_zero
  min_history_ratio: 0.3         # avaliado pela plataforma
```

Justificativas curtas: o `min_delay_s` repete o que foi validado (não há dado melhor); `slow_after_s` fica a 3 vezes o pior caso derivado; `min_bytes` fica a 20% do tamanho real; `min_valid_ratio` fica a 57% do valor observado (0,88). `max_requests_per_hour` vem da conta da seção 4.4.

`notes` e `last_verified` (D14) continuam. Sugiro acrescentar `expect.last_calibrated: 2026-12-04` como data, na mesma lógica de `last_verified` (a validação Pydantic já pegou YAML lendo data como texto na PoC-2).

## 8. Calibração com dados reais

O que as PoCs permitem (e o que não): ver seção 2.2. Faltam latência medida e qualquer 429 ou 403 do `curl_cffi`. Regras de calibração a partir de agora:

| Parâmetro | Dado necessário | Regra de ajuste |
| --- | --- | --- |
| `slow_after_s` | `request_log.elapsed_ms`, >= 50 amostras | `max(8, 3 x p95)` |
| `min_delay_s` | 14 dias e >= 500 requisições sem 429, 403 ou bloqueio | Reduzir em passos de 20%, piso 3 s; qualquer 429/403 volta ao valor anterior x1,5. (O Busca-rodas usava 2 a 5 s [V], mas não sei se levou bloqueios [NV]; não serve de prova) |
| `min_bytes` | tamanhos de respostas OK | 20% do menor tamanho OK dos últimos 30 dias |
| `min_items` | válidos na página 1, 30 execuções | 40% do mínimo observado |
| `min_valid_ratio` | razão por página | 60% do mínimo observado |
| `thresholds` | `source_health` e aberturas | Se a primeira sonda fecha o disjuntor quase sempre, os limites estão baixos; se ele abre tarde demais, o bloqueio durou várias execuções |
| `max_requests_per_hour` | `request_log` agrupado por hora | Maior pico observado x 2 |

Instrumentação mínima obrigatória no motor: `elapsed_ms`, `bytes`, `status`, `kind`, `attempt`, `waited_s` e `multiplier` por requisição. Sem isso nenhuma calibração é possível, e a PoC não os registrava.

Ao repetir a verificação no equipamento final (pergunta aberta no registro), aproveitar para medir latência: ~10 requisições espaçadas, mesma política de 7 a 11 s, e gravar `elapsed_ms`.

## 9. Esboço em Python assíncrono

### 9.1 Princípios

- Relógio injetável (`now()` e `sleep()`); `FakeClock.sleep` avança o tempo sem esperar, então os testes rodam em milissegundos.
- `Fetcher` injetável (o mesmo `FakeFetcher` da D15), que devolve `Raw` ou levanta `NetworkError`.
- O `Pacer.slot()` é um gerenciador de contexto assíncrono que segura o lock do domínio durante a requisição.
- Nada bloqueia o loop: só `await clock.sleep`.

### 9.2 Código (arquivo executado: `scratchpad/s2/guard.py`)

O arquivo abaixo foi executado com os testes da seção 9.3 (21 testes, 21 passaram, Python 3.11.15, pytest 9.2.0, sem rede). É um esboço de desenho, não o código final: o `HealthStore` e a persistência não estão incluídos, e a integração com extrator e paginação é descrita na seção 4.5.

```python
"""Esboço S2: espaçamento por domínio + retry + disjuntor + veredito de página.
Relógio injetável; sem rede. Não é o código final do motor."""
from __future__ import annotations

import asyncio
import contextlib
import email.utils
import random
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import AsyncIterator, Callable, Optional, Protocol


class Kind(str, Enum):
    OK = "ok"
    NETWORK = "network"
    RATE_LIMITED = "rate_limited"
    BLOCKED = "blocked"
    SERVER_ERROR = "server_error"
    CLIENT_ERROR = "client_error"
    UNEXPECTED_REDIRECT = "unexpected_redirect"
    PAYLOAD_MISSING = "payload_missing"
    LAYOUT_BROKEN = "layout_broken"


# ---------------------------------------------------------------- config
@dataclass
class Cfg:
    min_delay_s: float = 7.0
    jitter_s: float = 4.0
    max_delay_s: float = 120.0
    max_multiplier: float = 8.0
    on_throttle: float = 2.0          # 429/403
    on_slow: float = 1.5              # lento ou 5xx
    slow_after_s: float = 8.0
    decay: float = 0.8                # por sucesso, após decay_after
    decay_after: int = 2
    retries: dict = field(default_factory=lambda: {
        Kind.NETWORK: 2, Kind.RATE_LIMITED: 2, Kind.SERVER_ERROR: 2, Kind.PAYLOAD_MISSING: 1})
    backoff_base_s: float = 5.0
    backoff_cap_s: float = 60.0
    max_wait_in_run_s: float = 120.0  # Retry-After acima disso: não espera, aborta a execução
    thresholds: dict = field(default_factory=lambda: {
        Kind.BLOCKED: 2, Kind.RATE_LIMITED: 3, Kind.NETWORK: 5, Kind.SERVER_ERROR: 4,
        Kind.LAYOUT_BROKEN: 2, Kind.UNEXPECTED_REDIRECT: 2, Kind.PAYLOAD_MISSING: 3})
    open_base_s: float = 1800.0
    open_cap_s: float = 21600.0
    max_requests_per_run: int = 12
    block_markers: tuple = ("you have been blocked", "cf-error", "Attention Required")
    allowed_hosts: tuple = ()
    min_bytes: int = 0


# ---------------------------------------------------------------- relógio
class Clock(Protocol):
    def now(self) -> float: ...
    async def sleep(self, s: float) -> None: ...


class SystemClock:
    def now(self) -> float:
        return time.time()

    async def sleep(self, s: float) -> None:
        await asyncio.sleep(max(0.0, s))


class FakeClock:
    def __init__(self, t: float = 1_000_000.0) -> None:
        self.t = t
        self.sleeps: list[float] = []

    def now(self) -> float:
        return self.t

    async def sleep(self, s: float) -> None:
        self.sleeps.append(s)
        self.t += max(0.0, s)


# ---------------------------------------------------------------- resposta e classificação
@dataclass
class Raw:
    status: int
    headers: dict = field(default_factory=dict)
    text: str = ""
    final_url: str = ""
    elapsed_s: float = 0.5


class NetworkError(Exception):
    pass


class BreakerOpen(Exception):
    def __init__(self, until: float) -> None:
        super().__init__(f"disjuntor aberto até {until}")
        self.until = until


class BudgetExceeded(Exception):
    pass


def parse_retry_after(value: Optional[str], now: float, cap: float = 21600.0) -> Optional[float]:
    """Segundos (inteiro) ou HTTP-date. Inválido -> None; data passada -> 0."""
    if not value:
        return None
    v = value.strip()
    if v.isdigit():
        return min(float(v), cap)
    try:
        when = email.utils.parsedate_to_datetime(v).timestamp()
    except (TypeError, ValueError):
        return None
    return min(max(0.0, when - now), cap)


@dataclass
class Outcome:
    kind: Kind
    retry_after: Optional[float] = None


def classify(raw: Raw, cfg: Cfg, now: float) -> Outcome:
    ra = parse_retry_after(raw.headers.get("Retry-After"), now)
    low = raw.text[:200_000].lower()
    if any(m.lower() in low for m in cfg.block_markers):
        return Outcome(Kind.BLOCKED)
    if raw.status == 429:
        return Outcome(Kind.RATE_LIMITED, ra)
    if raw.status == 403:
        return Outcome(Kind.BLOCKED)
    if raw.status >= 500:
        return Outcome(Kind.SERVER_ERROR, ra)
    if raw.status >= 400:
        return Outcome(Kind.CLIENT_ERROR)
    if cfg.allowed_hosts and raw.final_url:
        host = raw.final_url.split("/")[2] if "//" in raw.final_url else ""
        if host not in cfg.allowed_hosts:
            return Outcome(Kind.UNEXPECTED_REDIRECT)
    if len(raw.text) < cfg.min_bytes:
        return Outcome(Kind.PAYLOAD_MISSING)
    return Outcome(Kind.OK)


# ---------------------------------------------------------------- espaçamento (um por domínio)
class Pacer:
    def __init__(self, cfg: Cfg, clock: Clock, rng: random.Random) -> None:
        self.cfg, self.clock, self.rng = cfg, clock, rng
        self.mult = 1.0
        self.next_at = 0.0
        self.ok_streak = 0
        self._lock = asyncio.Lock()

    @contextlib.asynccontextmanager
    async def slot(self) -> AsyncIterator["Pacer"]:
        async with self._lock:               # concorrência 1 por domínio
            await self.clock.sleep(self.next_at - self.clock.now())
            yield self

    def report(self, kind: Kind, elapsed_s: float, not_before_s: Optional[float] = None) -> None:
        c = self.cfg
        if kind in (Kind.RATE_LIMITED, Kind.BLOCKED):
            self.mult, self.ok_streak = min(self.mult * c.on_throttle, c.max_multiplier), 0
        elif kind is Kind.SERVER_ERROR or elapsed_s > c.slow_after_s:
            self.mult, self.ok_streak = min(self.mult * c.on_slow, c.max_multiplier), 0
        elif kind is Kind.OK:
            self.ok_streak += 1
            if self.ok_streak >= c.decay_after:
                self.mult = max(1.0, self.mult * c.decay)
        delay = min((c.min_delay_s + self.rng.uniform(0, c.jitter_s)) * self.mult, c.max_delay_s)
        self.next_at = self.clock.now() + max(delay, not_before_s or 0.0)


# ---------------------------------------------------------------- disjuntor (um por fonte)
class State(str, Enum):
    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"


class Breaker:
    def __init__(self, cfg: Cfg, clock: Clock) -> None:
        self.cfg, self.clock = cfg, clock
        self.state = State.CLOSED
        self.fails: dict[Kind, int] = {}
        self.trips = 0
        self.open_until = 0.0
        self.probing = False

    def allow(self) -> bool:
        if self.state is State.CLOSED:
            return True
        if self.state is State.OPEN and self.clock.now() >= self.open_until:
            self.state, self.probing = State.HALF_OPEN, True
            return True
        return False                          # aberto, ou meia-abertura com sonda em voo

    def _open(self, min_s: float) -> None:
        dur = min(self.cfg.open_base_s * 2 ** self.trips, self.cfg.open_cap_s)
        self.state, self.probing = State.OPEN, False
        self.open_until = self.clock.now() + max(dur, min_s)
        self.trips += 1

    def record(self, kind: Kind, retry_after: Optional[float] = None) -> None:
        if kind is Kind.CLIENT_ERROR:
            return                            # erro de configuração: não conta
        if kind is Kind.OK:
            self.fails.clear()
            if self.state is State.HALF_OPEN:
                self.state, self.trips, self.probing = State.CLOSED, 0, False
            return
        if self.state is State.HALF_OPEN:
            self._open(retry_after or 0.0)
            return
        n = self.fails[kind] = self.fails.get(kind, 0) + 1
        if n >= self.cfg.thresholds.get(kind, 3):
            self._open(retry_after or 0.0)
            self.fails.clear()


# ---------------------------------------------------------------- fachada
@dataclass
class FetchResult:
    ok: bool
    kind: Kind
    raw: Optional[Raw]
    attempts: int


class Guard:
    def __init__(self, fetcher, cfg: Cfg, clock: Clock, pacer: Pacer, breaker: Breaker,
                 rng: random.Random) -> None:
        self.fetcher, self.cfg, self.clock = fetcher, cfg, clock
        self.pacer, self.breaker, self.rng = pacer, breaker, rng
        self.used = 0

    async def get(self, url: str, validate: Optional[Callable[[Raw], Kind]] = None) -> FetchResult:
        attempt, last = 0, Outcome(Kind.NETWORK)
        raw: Optional[Raw] = None
        while True:
            if not self.breaker.allow():
                if attempt == 0:
                    raise BreakerOpen(self.breaker.open_until)
                return FetchResult(False, last.kind, raw, attempt)
            if self.used >= self.cfg.max_requests_per_run:
                raise BudgetExceeded()
            self.used += 1
            attempt += 1
            async with self.pacer.slot() as p:
                try:
                    raw = await self.fetcher.get(url)
                    last = classify(raw, self.cfg, self.clock.now())
                    if last.kind is Kind.OK and validate is not None:
                        last = Outcome(validate(raw))   # veredito de conteúdo, registrado uma só vez
                    elapsed = raw.elapsed_s
                except NetworkError:
                    raw, last, elapsed = None, Outcome(Kind.NETWORK), 0.0
                backoff = None
                if last.kind is not Kind.OK:
                    cap = min(self.cfg.backoff_cap_s, self.cfg.backoff_base_s * 2 ** (attempt - 1))
                    backoff = self.rng.uniform(0, cap)              # full jitter
                p.report(last.kind, elapsed, max(last.retry_after or 0.0, backoff or 0.0))
            self.breaker.record(last.kind, last.retry_after)
            if last.kind is Kind.OK:
                return FetchResult(True, Kind.OK, raw, attempt)
            if (attempt > self.cfg.retries.get(last.kind, 0)
                    or (last.retry_after or 0) > self.cfg.max_wait_in_run_s):
                return FetchResult(False, last.kind, raw, attempt)


# ---------------------------------------------------------------- veredito de conteúdo
class Verdict(str, Enum):
    OK = "ok"
    END_OF_RESULTS = "end_of_results"     # fim legítimo
    LEGIT_EMPTY = "legit_empty"           # total declarado = 0
    LAYOUT_BROKEN = "layout_broken"
    PAYLOAD_MISSING = "payload_missing"
    BELOW_MIN = "below_min"               # aviso, não derruba


def judge_page(page: int, items_found: bool, raw_n: int, valid_n: int, total: Optional[int],
               page_size: int = 50, min_items: int = 20, min_valid_ratio: float = 0.5) -> Verdict:
    if not items_found:
        return Verdict.PAYLOAD_MISSING
    if raw_n == 0:
        if total == 0:
            return Verdict.LEGIT_EMPTY
        if total is not None and page > 1 and (page - 1) * page_size >= total:
            return Verdict.END_OF_RESULTS
        return Verdict.LAYOUT_BROKEN       # vazio com total>0 ou sem total para confirmar
    if valid_n / raw_n < min_valid_ratio:
        return Verdict.LAYOUT_BROKEN       # seletor/campo obrigatório mudou
    if page == 1 and valid_n < min_items and (total is None or total >= min_items):
        return Verdict.BELOW_MIN
    return Verdict.OK

```

Uso na camada de execução (pseudocódigo). O veredito de conteúdo entra no `Guard` por um callback `validate`, para que o disjuntor registre **um só resultado por requisição**. Foi um defeito que o esboço inicial tinha: registrar `OK` de transporte e depois `layout_broken` zerava os contadores a cada execução e o disjuntor de layout nunca abria. Corrigido e coberto por teste.

```python
async def run_source(spec, params, guard_factory, extractor):
    guard = guard_factory(spec)                      # Pacer do domínio, Breaker da fonte
    stats = RunStats(source=spec.source, robots_policy=spec.robots_policy)
    for page in range(1, spec.paginate.max_pages + 1):
        box = {}
        def validate(raw):                           # roda o extrator e o veredito de conteúdo
            ex = box["ex"] = extractor(raw.text)     # items_found, raw_n, valid_n, total
            v = box["v"] = judge_page(page, ex.items_found, ex.raw_n, ex.valid_n, ex.total,
                                      **spec.expect.limits())
            return {Verdict.LAYOUT_BROKEN: Kind.LAYOUT_BROKEN,
                    Verdict.PAYLOAD_MISSING: Kind.PAYLOAD_MISSING}.get(v, Kind.OK)
        try:
            res = await guard.get(build_url(spec, params, page), validate=validate)
        except BreakerOpen as e:  stats.stop("breaker", until=e.until); break
        except BudgetExceeded:    stats.stop("budget"); break
        if not res.ok:            stats.fail(res.kind); break      # nunca devolve [] como sucesso
        stats.add_page(box["v"], box["ex"])
        if box["v"] in (Verdict.END_OF_RESULTS, Verdict.LEGIT_EMPTY):
            stats.stop("end_of_results"); break
    return stats.finish()                            # define outcome e código de saída
```

Efeito colateral útil: como `payload_missing` passa pelo mesmo caminho, o retry de 1 vez vale também para container ausente (a página volta a ser buscada uma vez).

### 9.3 Estratégia de testes

Todos herméticos (sem rede), `FakeClock`, `ScriptedFetcher` e `random.Random(1)` fixo. Rodados em `scratchpad/s2/test_guard.py`.

| Cenário | O que afirma | Resultado |
| --- | --- | --- |
| 429 com `Retry-After: 30` e depois 200 | 2 tentativas; as 2 chamadas ao fetcher distam >= 30 s; multiplicador 2,0 e depois decai com sucessos | passou |
| 429 com `Retry-After: 3600` | 1 chamada só (não espera dentro da execução); `next_at` fica >= 3600 s à frente | passou |
| 403 com página de bloqueio, repetido | sem retry no mesmo `get`; fechado após o 1º; **aberto após o 2º**; 3ª chamada levanta `BreakerOpen` e o fetcher não é chamado | passou |
| Meia-abertura | após `open_until`: sonda falha reabre com pausa >= 2x; sonda ok fecha e zera `trips` | passou |
| 200 com texto `Attention Required` | classificado `blocked` | passou |
| Rede, depois 503, depois 200 | 3 tentativas e sucesso | passou |
| Orçamento por execução | 3ª requisição com limite 2 levanta `BudgetExceeded` | passou |
| Espaçamento | 4 chamadas seguidas: todos os intervalos entre 7 e 11 s | passou |
| Redirect para host fora de `allowed_hosts` | `unexpected_redirect` | passou |
| `Retry-After` | inteiro, data futura, data passada, lixo e ausente | passou |
| Layout quebrado em 2 execuções seguidas (via `validate`) | sem retry; 2ª abre o disjuntor (não é zerado pelo sucesso de transporte) | passou |
| `payload_missing` via `validate` | retenta 1 vez e falha na 2ª | passou |
| Veredito de página (9 casos parametrizados) | total 0 = zero legítimo; total > 0 e vazio = layout quebrado; sem total = layout quebrado; array ausente = `payload_missing`; página 8 com total 340 = fim; razão de válidos 0/57 = layout quebrado; 50/57 = ok; 10 válidos = `below_min` | passou |

Total: **21 testes, 21 passaram** (`pytest -q`, 0,26 s). Cenários que ainda faltam no motor real: teste de integração com o scheduler (lock por fonte mais pacer compartilhado, duas execuções simultâneas), persistência do `HealthStore` em SQLite (reinício reaproveita `open_until` e `next_at`), teste de contrato do `Fetcher` real do `curl_cffi` convertendo exceções em `NetworkError` (precisa checar a hierarquia de exceções [NV]), e golden test de estatísticas M9 com as 9 fixtures reais devolvendo `ok` e com `venda_terrenos` gerando `identical_result_set`.

## 10. Interação com `robots_policy` e `Crawl-delay`

| Aspecto | `strict` | `ignore` (OLX, D17) |
| --- | --- | --- |
| Busca do robots.txt | Sim, 1 vez, cache de até 24 h (a RFC 9309 manda não usar cache mais velho que isso, salvo indisponibilidade [V]). A requisição passa pelo `Guard` e conta no orçamento | **Não busca** (poupa uma requisição; a escolha é só registrada no log, M14) |
| `Disallow` | Respeitado antes de cada URL; URL bloqueada nem entra na fila (para a OLX isso corta `o=`, `ps/pe`, `rs/re`) | Ignorado |
| `Crawl-delay` | Lido e aplicado como piso: `min_delay_s_efetivo = max(spec, Crawl-delay)` | Ignorado; vale só o espaçamento da spec |
| Falha ao ler o robots.txt | Ver abaixo | Não se aplica |

- **Crawl-delay não faz parte da RFC 9309**, que só define `user-agent`, `allow` e `disallow` [V]; é extensão. A `urllib.robotparser` da biblioteca padrão expõe `crawl_delay()` e devolve `None` quando ausente ou inválido [V]. Usar o parser da biblioteca padrão para isso é suficiente [Decisão].
- **Falha ao obter o robots.txt em modo `strict`.** RFC 9309: 4xx = "não disponível", o rastreador pode acessar tudo; 5xx = "inalcançável", deve-se presumir proibição total [V]. A `urllib.robotparser` faz diferente em um ponto: **401 e 403 viram "proibir tudo"** (leitura do código-fonte do CPython) [V]. Recomendação: 5xx = falha `server_error` e fonte não roda; **403 = `blocked`** (provável bloqueio, não "liberado" como diria a RFC para 4xx); outros 4xx = liberado [Confirmar]. Em nenhum caso o robots.txt falho vira "liberado" sem registro.
- **Espaçar não torna permitida uma URL bloqueada** (nota da D16): o espaçamento reduz carga, mas não substitui `robots_policy`. As duas coisas são independentes e ambas registradas.
- **O robots.txt da OLX tem `Crawl-delay`?** O estudo 01 descreveu um bloco `User-agent: *` com ~600 `Disallow` e não menciona `Crawl-delay` [V no estudo, mas não é prova de ausência]. Não consultei o arquivo agora (regra de não fazer requisições à OLX), então é [NV]. Sob `ignore` o valor nem seria lido. Se o usuário quiser respeitar o `Crawl-delay` mesmo com `ignore`, a alternativa é um campo `robots_policy: ignore_disallow` (lê o arquivo só para esse valor); não recomendo no MVP por custo de uma requisição extra por 24 h e e porque não sei qual valor o site declara [NV]; a decisão é do usuário [Confirmar].

## 11. Perguntas para confirmação do usuário

1. **Valores iniciais** de espaçamento (7 s + jitter de 0 a 4 s) e de limites do disjuntor (403: 2 seguidos; pausa 30 min a 6 h), sabendo que não há nenhum 429 ou 403 do `curl_cffi` observado. Aceitar como ponto de partida a recalibrar?
2. **Código de saída da CLI:** 0 ok, 1 parcial ou degradado, 2 falha. Confere?
3. **Push só na abertura do disjuntor** (e no fechamento), mudando o "falha sem push" do Busca-rodas?
4. **Botão "tentar agora"** (reabertura manual do disjuntor) na tela de fontes?
5. **`robots_policy: ignore` não busca o robots.txt** e portanto ignora `Crawl-delay`. Ou prefere ler só o `Crawl-delay`?
6. **Falha de leitura do robots.txt em `strict`:** 5xx para a fonte; 403 conta como bloqueio; outros 4xx liberam. Confere?
7. **`--state-file` na CLI** para dar memória ao disjuntor fora do servidor, ou só memória por execução no MVP?
8. **Uma rodada autorizada futura** com 1 busca deliberadamente vazia e ~10 requisições medindo latência, para observar o formato real de "zero resultados" e calibrar `slow_after_s` (hoje só inferimos latência de `mtime`).
9. **Uso de `registrar_verificacao` do Busca-rodas:** confirmar no S3 que execução `partial` ou `failed` nunca marca anúncio como sumido.

## 12. Fontes

Acessadas em 2026-12-04, via leitura da página, salvo indicação.

| # | URL | Uso |
| --- | --- | --- |
| 1 | https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Retry-After | Formatos (segundos, data HTTP) e códigos em que se aplica (429, 503, 301) |
| 2 | https://www.rfc-editor.org/rfc/rfc6585.html#section-4 | 429: `Retry-After` opcional, caches não armazenam 429 |
| 3 | https://www.rfc-editor.org/rfc/rfc9110.html | 403: não repetir automaticamente com as mesmas credenciais (seção 15.5.4). A seção 10.2.3 (`Retry-After`) **não** foi lida; as partes que abri não a continham |
| 4 | https://martinfowler.com/bliki/CircuitBreaker.html | Estados, limite de falhas, tempo de reinício, monitoramento e reinício manual |
| 5 | https://learn.microsoft.com/en-us/azure/architecture/patterns/circuit-breaker | Contador por janela, meia-abertura limitada, pausa crescente, tipos de exceção, "accelerated circuit breaking" com 429/503, retry combinado com disjuntor, reinício manual |
| 6 | https://aws.amazon.com/blogs/architecture/exponential-backoff-and-jitter/ | **Corpo não lido** (a página veio só com menus); consta aqui pelo resumo do resultado de busca; fórmulas [NV] |
| 7 | https://www.rfc-editor.org/rfc/rfc9309.html | Protocolo robots: `Crawl-delay` fora da RFC; 4xx = acessível, 5xx = proibição total; cache de até 24 h |
| 8 | https://docs.python.org/3/library/urllib.robotparser.html | `crawl_delay()` e `request_rate()` devolvem `None` quando ausentes; a página não documenta o tratamento de status |
| 9 | https://raw.githubusercontent.com/python/cpython/main/Lib/urllib/robotparser.py | Código: 401/403 = proibir tudo, outros 4xx = liberar tudo, 5xx = proibir tudo |
| 10 | https://developers.cloudflare.com/support/troubleshooting/http-status-codes/cloudflare-1xxx-errors/error-1015/ | Erro 1015 = limite de taxa; esperar; a página não diz o status HTTP |
| 11 | https://curl-cffi.readthedocs.io/en/latest/quick_start.html | `AsyncSession`, `r.url`, `r.history`, `allow_redirects` |
| 12 | https://curl-cffi.readthedocs.io/en/latest/api.html | `timeout` float ou tupla (semântica da tupla não descrita); `CurlError` e `HTTPError` citados; hierarquia completa de exceções não lida |
| 13 | Arquivos locais: `00-decisoes.md`, `01-estudo-scraping-typescript.md`, `prd.md`, `poc1/poc1.py`, `poc1/fixtures/report.json`, `poc2/olx-imoveis.yaml`, `poc2/out/*.jsonl`, `poc3/poc3.py`, `poc3/fixtures/report.json` e `mtime` das fixtures; Busca-rodas `Scraper/engines/adaptive_scraper.py` e `Scraper/scheduler.py` | Evidência de comportamento e dados observados |
| 14 | `(pasta temporária, não versionada)/guard.py` e `test_guard.py` | Esboço e testes executados (21 de 21). Pasta temporária: o código completo está reproduzido na seção 9.2 |

**Não verificado neste estudo:** formato do payload da OLX quando a busca realmente não tem resultados; `Crawl-delay` no robots.txt da OLX; Termos de Uso da OLX; hierarquia de exceções do `curl_cffi`; latências reais (apenas limite superior derivado de `mtime`); limites de taxa da OLX; comportamento do Cloudflare diante de retries (o argumento contra retentar 403 é prudência, apoiado na RFC 9110 só quanto a credenciais).
