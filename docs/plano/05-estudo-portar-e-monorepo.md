# Estudo S4 — o que portar do Busca-rodas e como organizar o monorepo

> **Nota (2026-12-07):** partes deste estudo foram superadas: códigos de saída do CLI (D53), argumentos do CLI na S4 (D54), descoberta de vertical (D55), golden "byte a byte" da fatia 2 (D46), finalidade da fatia 3 por `listingCategoryId` e não por prefixo de `tipo_imovel` (D32), nome da distribuição da vertical `scraper-imoveis` (D42), dependências do engine (D47), `--fetcher fake` substituído pelo `ArquivoFetcher` (D57), comando `scraper-engine scrape` (D62), fatia 5 dividida em S5a e S5b (D73). Parâmetros como objeto com `venda`/`aluguel` (D77, não "lista de blocos" nem `compra` da seção 3.5); busca e paginação em D78 a D84. Ver `docs/decisoes/`.

> **Nota (2026-12-11):** a S6 segue D97 a D105 e a S7 segue D106 a D108. Na fatia 7: um único processo agendador e um laço (D107); "falha de uma fonte não afeta as outras" vale entre monitoramentos, e dentro de um monitoramento vale a D105, item 4; a "segunda instância" não é coordenada no MVP (S2, 4.5; D107).

Data: 2026-12-04. Escopo: planejamento antes do bootstrap do repositório `Scraper-Imoveis`. Nada foi clonado, publicado ou enviado; nenhuma requisição foi feita à OLX ou a outro site alvo de scraping. Pesquisa web só em documentação, licenças e registros de pacotes (acessos em 2026-12-04, listados em "Fontes").

Convenção: **[V]** verificado (li o código, a página ou o registro citado); **[NV]** não verificado (lembrança, inferência ou item que depende de teste); **[DECISÃO]** precisa de confirmação do usuário.

Referência do Busca-rodas: `origin/main` em `080bdb1` (inclui a PR #12; `git show origin/main:<caminho>`). O worktree local está atrás (`4db4cf5`). Todos os números de linha abaixo são de `origin/main`. Fixar esse SHA como "ponto de congelamento" da portagem (ver riscos).

---

## 0. Resumo executivo e decisões recomendadas

| # | Recomendação | Status |
| --- | --- | --- |
| R1 | **Não portar `db.py` nem `offer_store.py` como estão.** Reescrever sobre o modelo do S3 (preços `preco_venda`/`preco_aluguel`, `parametros_json`, coluna `vertical`, histórico por período). Usar o código e os testes do Busca-rodas como **especificação de comportamento** (novidade, reaparição, favorito/exclusão escopados, cascata) | Recomendado; depende do S3 |
| R2 | **Portar quase intactos** só módulos puros: `proximidade.js` (+ teste), `municipios.json`, `useMunicipios`, `localidades.js`, os helpers de texto/UF/região de `localizacao.py`, e o padrão de teste do `test_scheduler.py` (fakes injetados) | Recomendado |
| R3 | **Nomes de pacote Python sem colisão:** `scraper_engine`, `scraper_platform`, `scraper_imoveis`. O diretório pode se chamar `platform/`, mas o pacote **não** pode se chamar `platform` (colide com o módulo `platform` da biblioteca padrão) [V: o módulo existe na stdlib] | Recomendado |
| R4 | **Regra de dependência verificada por teste de arquitetura** (varredura de imports com `ast`) e por um job de CI que instala só o `engine` e roda os testes dele | Recomendado |
| R5 | **Python `>=3.11`**, matriz de CI 3.11 a 3.14. 3.10 chegou ao fim de vida em 2026-10-01 [V]; `curl_cffi` 0.17.0 e `pywebpush` 2.5.0 exigem `>=3.10` [V]; o Dockerfile do Busca-rodas usa 3.9 [V], incompatível com as versões atuais | Recomendado |
| R6 | **Licença: Apache-2.0** (alternativa: MIT) | **[DECISÃO]** |
| R7 | **PWA apenas** no MVP, com uma interface `NotificationChannel` no servidor para não fechar a porta ao app nativo | **[DECISÃO]** (já aberta) |
| R8 | **Front em TypeScript** (o do Busca-rodas é JavaScript) com cliente de API único, URL e token configuráveis em tempo de execução, e formulário de monitoramento dirigido por schema da vertical | Recomendado |
| R9 | **Fixtures:** não commitar as 9 páginas HTML completas da OLX (8,8 MB, conteúdo de terceiros) em repositório público sem decidir; guardar o payload reduzido e anonimizado | **[DECISÃO]** |
| R10 | **Scheduler:** manter APScheduler 3.x (fixar `<4`; só há 4.0.0a1 a a6 no PyPI [V]), em um único processo, com a fonte da verdade na tabela `monitoramento` (padrão do Busca-rodas, que é bom) | Recomendado |
| R11 | **Limite por fonte compartilhado entre processos** (estado em tabela SQLite), pois o `asyncio.Lock` do Busca-rodas só vale dentro de um processo | Recomendado; detalhar no S2 |
| R12 | **`municipios.json` (209 KB): confirmar a origem e a licença dos dados de latitude e longitude antes de publicar** | **[DECISÃO]/pendência** |

---

## 1. Inventário do Busca-rodas

Critérios: **Como está** (copiar e ajustar caminhos), **Adaptando** (a estrutura serve, o conteúdo muda), **Reescrever** (usar só como referência), **Descartar**. Esforço P (menos de meio dia), M (1 a 2 dias), G (mais de 2 dias). Risco A/M/B.

### 1.1 Backend (`Scraper/`)

| Módulo (linhas) | O que faz [V] | Classe | Motivo | Esforço / risco | Destino |
| --- | --- | --- | --- | --- | --- |
| `api.py` (663) | Rotas FastAPI: monitoramentos (CRUD, estado, ofertas, novidades, vista-todas, favorito, exclusão), `/scrape` avulso, `/notifications/*`, `/ofertas*`, `/stats/*`, `/cron/status` | **Reescrever**, reaproveitando o **desenho das rotas** | Acoplada a veículos: `_validar_parametros_avulso` exige `modelo` e campos de veículo; `PUT /parameters` e `/results` leem JSON em disco; `OfferStore()`, `NotificationService()` e `DifferenceDetector()` instanciados **na importação**; `Dict[str, Any]` no lugar de modelos Pydantic; `@app.on_event` (obsoleto no FastAPI atual [NV]); CORS com origens fixas (`localhost:5173`); sem autenticação; `print` | G / M | `platform/src/scraper_platform/api/` com `create_app(settings)`, roteadores por recurso, modelos Pydantic, dependência de token |
| `scheduler.py` (299) | `MonitoramentoScheduler` (APScheduler `AsyncIOScheduler`): um job por Monitoramento ativo, presets de frequência (`30m`..`diario`) em `CronTrigger`, restore a partir da tabela, `coalesce`, `max_instances=1`, `misfire_grace_time=3600`; `FonteLocks` (lock por fonte); falha parcial tolerada; push por execução respeitando `notificar` | **Adaptando** | A estrutura é boa e testável (dependências injetáveis). Mudar: `_listar_fontes` devolve **todas** as fontes (falta filtro por vertical, requisito I10); `TZ` fixo `America/Sao_Paulo` vira configuração; `print` vira logging; `FonteLocks` precisa de limite compartilhado entre processos (ver 6.2); `AdaptiveScraper` vira o `Pipeline` do motor | M / M | `platform/.../scheduling/` |
| `offer_store.py` (1177) | Domínio e persistência: `registrar_verificacao` (novidade, reaparição), listagem com filtros/ordenação, favorito/exclusão globais **e** escopados (`marca_anuncio`), CRUD de monitoramento, parâmetros, cidade de referência, resumo do painel | **Reescrever** (portar o comportamento, não o código) | Mistura persistência, regra de domínio e validação em 1.177 linhas; parâmetros fixos `marca/modelo/ano_*`; coluna `data_leilao`; colunas globais de favorito/exclusão **e** a tabela escopada convivendo (legado); filtros de região com `REGIOES` importado de `localizacao`; identidade do anúncio por `normalizar_link`, enquanto a identidade decidida é o `listId` (I8); preço `REAL` sem a separação venda/aluguel (D19). A PR #10 reescreve boa parte disto (ver 6.3) | G / **A** | `platform/.../store/` dividido em `monitoramentos.py`, `anuncios.py`, `marcas.py`, `verificacoes.py` sobre SQL numerado |
| `db.py` (388) | Conexão SQLite (WAL, `foreign_keys`, `check_same_thread=False` + lock), `_SCHEMA` v4, `init_db`, arquivamento de banco legado por `VACUUM INTO`, seed do monitoramento "Vans e utilitários" | **Reescrever** (aproveitar 3 ideias) | Migrações ad hoc (`_migrar_v2/v3/v4`, `_migrar_colunas_localizacao`, `_migrar_referencia_monitoramento`); duas delas **não** sobem a versão do schema por decisão documentada no próprio código, justamente o que `schema_version` + SQL numerado (D15) resolve. Aproveitar: WAL, `foreign_keys=ON`, `VACUUM INTO` para backup antes de migrar. Descartar: arquivamento Q10, seed de vans, `schema_info` | M / M | `platform/.../db/` + `migrations/0001_*.sql` |
| `notification_service.py` (185) | Web Push (VAPID) com `pywebpush`; inscrições em `subscriptions.json`; copy "N novidade(s) em 'título'", reaparecido, deep-link `/?tab=monitoramentos&monitoramento=ID[&excluidos=1]`; remove inscrição em 404/410; `_formatar_preco` tolera preço nulo | **Adaptando** | Manter: protocolo do payload, remoção de inscrições mortas, tolerância a preço nulo (corrigido na PR #12). Mudar: inscrições vão para tabela `push_subscription`; ícone `/car-icon.svg`, `mailto:admin@buscador-veiculos.com` e emoji do carro estão fixos no código; texto vem de modelos da vertical (I12); chamadas síncronas dentro do loop async (o `pywebpush` 2.5.0 passou a depender de `aiohttp` [V], então pode haver API assíncrona [NV]; senão `asyncio.to_thread`) | M / B | `platform/.../notifications/` com `NotificationChannel` (Protocol) e `WebPushChannel` |
| `localizacao.py` (271) | Texto de localização, UF, região, cidade/bairro; **e** `locais_olx` (lê o payload `self.__next_f` da OLX por regex) | **Dividir:** parte A **adaptando**, parte B **descartar** | A (stdlib pura: `limpar_texto`, `normalizar_uf`, `uf_de_estado`, `regiao_da_uf`, `dividir_cidade_bairro`, `parse_cidade_estado`, `REGIOES`, `UFS`): plugin opcional de geografia do Brasil (M11). B (`_RX_RSC_CHUNK`, `_RX_ADS`, `locais_olx`, `list_id_do_link`): substituída pelo extrator `rsc_json` genérico, já validado na PoC-2 | M / B | A: `engine/.../plugins/geo_br.py` (ou pacote próprio, ver 2.1). B: nada |
| `difference_detector.py` (150) | Histórico em `results/scrape_history.json`, hash MD5 de `titulo\|link\|site\|preco\|localizacao`, usado só por `/stats/*` | **Descartar** | Novidade já é feita no banco por Monitoramento; hash inclui o título, o que contraria D18; estado em arquivo global. Só `test_localizacao.py` o importa | P / B | — |
| `main.py` (69) | CLI antigo: roda todas as fontes sob `FONTES`, grava `resultados.json`, persiste se `SCRAPER_CLI_RUN=1` | **Descartar** | Substituído pelo `scrape` do motor (M12) e por um comando da plataforma; a variável de ambiente como chave de comportamento é um remendo | P / B | `engine/.../cli.py` e `platform/.../cli.py` |
| `engines/adaptive_scraper.py` (113) | `requests.get` síncrono com `impersonate="chrome110"` dentro de `async def`, delay aleatório 2 a 5 s, sem paginação, erro vira `[]`, `print`, grava HTML de debug sempre | **Reescrever** | É o núcleo que D2 manda substituir. Reaproveitar só a **ideia** de `_filter_price_range` (faixa de preço pós-extração; item sem preço passa) como pós-processador da vertical, junto do filtro de cidade/bairro (D20) | G / M | `engine/` (pipeline) e `verticals/imoveis/` (filtros) |
| `engines/info_extract_helper.py` (177), `engines/pattern_manager.py` (61) | Extração CSS com fallbacks de veículo (km, cor, motor), builder de URL com `marca/modelo` e slots especiais da OLX | **Descartar** | Exatamente os acoplamentos listados na análise inicial | — | — |
| `config/site_patterns.json` (91) | Seletores CSS de 5 fontes de **veículos** | **Descartar** | Específico de veículos; a spec da OLX Imóveis é a do `poc2/olx-imoveis.yaml` | — | — |
| `config/parameters.json` (19) | Parâmetros do monitoramento semente de vans | **Descartar** | Seed de veículos | — | — |
| `generate_vapid_keys.py` (50) | Gera par VAPID com `cryptography` (ECDSA P-256), grava a privada em `.env`, imprime a pública para colar no front | **Adaptando** | Útil. Mudar: não colar a chave pública no código do front; o servidor a expõe em `GET /notifications/vapid-public-key` | P / B | `platform/.../cli.py` (`gen-vapid`) |
| `requirements.txt` (7 linhas, **sem versões**), `Dockerfile.scraper` (Python 3.9) | Dependências e imagem | **Descartar** | Substituídos por `pyproject.toml` + `uv.lock` e imagem com Python 3.12 | P / B | raiz e `docker/` |
| `docker-compose.yml` (36) | Dois serviços; front roda `npm run dev` em contêiner; volume com o código | **Adaptando** | Passa a servir o build estático do front; dados em volume nomeado; variáveis do `.env` | P / B | raiz |
| `SCRAPER_FUNCIONAMENTO.md` (798), `README.txt` (vazio) | Documentação do motor antigo | **Descartar** | Descreve o que será substituído | — | — |

### 1.2 Testes do backend (`Scraper/tests/`, 153 testes)

| Arquivo (testes) | Destino |
| --- | --- |
| `test_scheduler.py` (9) | **Adaptando, quase direto.** Usa `FakeScraper`, `FakeNotificador` e `store` em `tmp_path`: é o modelo do padrão `FakeFetcher` (D15). Cobre B-019, B-027, B-022, B-026, B-018, B-017 |
| `test_offer_store.py` (44), `test_monitoramentos.py` (25), `test_db.py` (7), `test_referencia_monitoramento.py` (9) | **Reescrever como especificação:** reaproveitar os **casos** (reaparição desfaz exclusão, favorito escopado, cascata ao deletar monitoramento, preço nulo) contra o novo store. Os de schema (`test_db`) não valem |
| `test_api_monitoramentos.py` (19) | **Adaptando.** Usa `TestClient` e injeta store/scheduler/scraper; mas depende do truque de apontar `SQLITE_PATH` para um diretório temporário **antes** de importar `api` (instâncias na importação). Com `create_app(settings)` o truque some |
| `test_localizacao.py` (36) | **Dividir** [NV: só li os imports]: testes puros de texto/UF/região vão para o plugin `geo_br`; os que usam `db`, `OfferStore` ou `DifferenceDetector` caem; os de `locais_olx` viram golden files do extrator |
| `test_extracao_e_push.py` (4) | Os de push: adaptar; os de extração: descartar |
| Padrão geral | Todos fazem `sys.path.insert(0, ...)`; com pacotes instalados pelo uv isso desaparece. Não há `conftest.py`, `pyproject.toml` nem CI [V: nenhum arquivo encontrado em `origin/main`] |

### 1.3 Front (`web-interface/`)

Stack atual [V]: React 18, Vite 4.4, Mantine 8.3 (adotado só em parte), **JavaScript** (sem TypeScript), CSS próprio de 540 linhas (`App.css`), único teste `node --test` em `proximidade.test.mjs`. Usam Mantine: `AnuncioItem`, `OffersTable`, `SeletorMinhaCidade` e `index.js`; o resto é HTML puro com `App.css`.

| Arquivo (linhas) | Classe | Motivo | Esforço / risco | Destino em `web/src/` |
| --- | --- | --- | --- | --- |
| `utils/proximidade.js` (78) + `proximidade.test.mjs` (86) | **Como está** (renomear para `.ts`) | Funções puras (Haversine, escala verde a vermelho até 2.000 km, índice por nome+UF), sem React nem rede; teste já existe | P / B | `geo/proximidade.ts` + teste (Vitest) |
| `data/municipios.json` (209 KB, uma linha) | **Como está**, com pendência de origem | Formato `[nome, UF, lat, lon]`. O comentário de `useMunicipios` diz "IBGE", mas **não achei no repositório o script que o gerou** [V: nenhum arquivo gerador listado]; origem e licença de lat/lon: [NV] | P / **M** | `geo/data/municipios.json` e um `scripts/gerar_municipios.py` documentado |
| `hooks/useMunicipios.js` (19) | **Como está** | Importação dinâmica do JSON; devolve lista e índice | P / B | `geo/useMunicipios.ts` |
| `utils/localidades.js` (22) | **Como está** | `REGIOES` e `NOMES_UF`. Duplica `localizacao.py` (o próprio comentário diz "espelha"). Mitigar: teste que compara as duas listas, ou o servidor entrega a tabela | P / B | `geo/localidades.ts` |
| `components/FiltroLocalidade.jsx` (141) | **Adaptando** | Lógica genérica e boa (marcar região marca os estados; estado intermediário; Esc e clique fora). Mas é HTML + CSS de `App.css` com cálculo manual de deslocamento do painel. Reescrever a casca com `Popover` + `Checkbox` do Mantine [NV: usar a prop de estado indeterminado] e manter a lógica de conjunto. Vira o widget `uf_multi` do formulário por schema | M / B | `schema/widgets/UfMulti.tsx` |
| `components/SeletorMinhaCidade.jsx` (45) | **Como está** (Mantine `Select` pesquisável) | Genérico; recebe `municipios`, devolve `{nome, uf, lat, lon}`. Vira o widget `municipio` | P / B | `schema/widgets/MunicipioSelect.tsx` |
| `components/MonitoramentoForm.jsx` (109) | **Reescrever** | Título, frequência, hora do diário, notificar e cidade de referência são genéricos; **o bloco de parâmetros** (`ParametrosEditor`) é de veículo. Passa a montar a parte "parâmetros" a partir do schema da vertical | M / M | `features/monitoramentos/MonitoramentoForm.tsx` + `schema/SchemaForm.tsx` |
| `components/ParametrosEditor.jsx` (74) | **Reescrever** | Colunas fixas `marca, modelo, ano_min, ano_max, preco_min, preco_max, localização`; `limparParametros` descarta linha sem `modelo` | M / M | substituído por `SchemaForm` |
| `components/MonitoramentosPanel.jsx` (231) | **Adaptando** | Lista, estados, execução, edição, deep-link; trocar textos de veículo; consumir cliente único | M / M | `features/monitoramentos/` |
| `components/OffersTable.jsx` (434, Mantine), `AnuncioItem.jsx` (212, Mantine) | **Adaptando** | Já em Mantine; colunas e campos de veículo (8 e 2 ocorrências de termos de veículo [V: `git grep`]) viram colunas dirigidas por schema (preço de venda ou de aluguel, total mensal, área, quartos, vagas, condomínio, IPTU) e cor de distância | G / M | `features/ofertas/` |
| `components/BuscaAvulsa.jsx` (89), `FilterBar.jsx` (91), `ResultsGrid.jsx` (29), `hooks/UseFilters.jsx` (49) | **Adaptando** | Busca avulsa usa o mesmo `SchemaForm`; filtro local por título (`UseFilters` filtra por `item.titulo`) deve ser removido ou limitado a busca de texto na lista, nunca como fonte de dado (D18) | M / B | `features/busca/` |
| `components/VehicleCard.jsx` (64) | **Descartar** | Cartão de veículo | — | novo `ListingCard` |
| `components/NotificationSettings.jsx` (141) | **Adaptando** | Fluxo de ativar, desativar e testar notificações está correto; trocar textos, usar Mantine | P / B | `features/notificacoes/` |
| `services/notificationService.js` (295) | **Adaptando** | Registra o SW, detecta inscrição antiga (FCM legado, chave VAPID diferente), assina com `applicationServerKey`, envia ao servidor. Mudar: **chave pública VAPID fixa no código** passa a vir da API; `API_BASE` do cliente único; remover IndexedDB de "sync" se o `sync` for descartado | M / M | `api/push.ts` + `pwa/` |
| `services/monitoramentosService.js` (109), `offersService.js` (125) | **Adaptando** | Cada um repete `const API_BASE = import.meta.env.VITE_SCRAPER_API \|\| 'http://localhost:8000'` [V]; `pedir()` trata `detail` do FastAPI (bom). Unificar em um cliente com URL e token configuráveis; `FREQUENCIAS` e `ESTADOS` ficam | M / B | `api/client.ts`, `api/monitoramentos.ts`, `api/ofertas.ts` |
| `utils/formatters.js` (179) | **Adaptando** [NV: não li o conteúdo] | Formatação de preço, datas; garantir centavos (D18/M10) e BRL | P / B | `utils/formatters.ts` |
| `public/sw.js` (133) | **Reescrever** sobre `injectManifest` | Ver 3.3: URL `http://localhost:8000` e `client.url.includes('localhost:5173')` fixos; `tag: 'new-offers'` fixa (notificações se substituem); `requireInteraction: true`; ícone de carro; **sem** manifesto, **sem** cache/`fetch` (não é instalável nem funciona offline) | M / M | `pwa/sw.ts` |
| `App.jsx` (88) | **Reescrever** | Abas por `useState` e deep-link lendo `window.location.search`; título e ícones de veículo. Manter o **contrato do deep-link** (`?tab=monitoramentos&monitoramento=ID&excluidos=1`) para push antigos | P / B | `App.tsx` + rotas |
| `index.js` (29), `index.html` (30) | **Adaptando** | `MantineProvider` e tema; HTML com emoji de carro e gradiente | P / B | `main.tsx`, `index.html` |
| `App.css` (540), `car-icon.svg`, `vite.config.js` (hack `esbuild loader jsx` para `.js`), `Dockerfile.web` (Node 18 rodando o servidor de desenvolvimento) | **Descartar** | Pendente da migração para Mantine; com `.tsx` o hack some; Node 18 está fora de suporte [NV] | — | — |

### 1.4 Documentação

| Arquivo | Classe | Nota |
| --- | --- | --- |
| `docs/CONTEXT.md` (glossário: Anúncio, Oferta, Verificação, Favorito, Exclusão, Arquivamento, Vista, Fonte, Novidade, Monitoramento, Busca Avulsa, Parâmetros de Busca) | **Adaptando** | Núcleo de linguagem do domínio; reescrever os exemplos (veículo, leilão) para imóveis e acrescentar Finalidade, Vertical, Spec, Fonte como spec. Os termos "Oferta" e "Estado da oferta" mudam conforme o S3 (a PR #10 redefine "Oferta") |
| `docs/DESENHO_MONITORAMENTOS.md`, `DESENHO_ABA_OFERTAS.md`, `DESENHO_EXCLUSAO_OFERTAS.md`, `PLANNING.md`, `PRD.md`, `ANALISE_TECNICA.md`, `RELATORIO_NOTIFICACOES.md`, `NOTIFICATIONS_README.md` | **Não copiar** [NV: não li o conteúdo] | Referenciar por SHA; trazer só o que o S3 pedir. Os identificadores `B-0xx` e `Q-xx` aparecem em código e testes; usar como rastro, não como numeração do novo projeto |

---

## 2. Layout do monorepo com uv workspaces

### 2.1 Árvore proposta

```
Scraper-Imoveis/
├── pyproject.toml              # raiz: workspace + ferramentas (ruff, mypy, pytest)
├── uv.lock                     # lockfile único [V: uv usa um uv.lock para o workspace]
├── .python-version             # 3.12 (versão de desenvolvimento)
├── .env.example                # nunca o .env
├── .gitignore  .gitattributes
├── LICENSE  NOTICE  README.md  CONTRIBUTING.md
├── docker-compose.yml
├── docker/
│   ├── platform.Dockerfile
│   └── web.Dockerfile          # build do Vite + servidor estático
├── .github/workflows/
│   ├── ci.yml                  # ruff, mypy, pytest (matriz), web
│   └── (sem workflow ao vivo: ver 2.7)
├── docs/
│   ├── decisoes/               # cópia curada de 00-decisoes.md, ADRs
│   ├── glossario.md            # CONTEXT.md adaptado
│   └── fontes/olx-imoveis.md   # decisão por fonte (D6, D17), data da verificação
├── scripts/
│   ├── gerar_municipios.py
│   ├── refresh_fixtures.py     # manual, faz requisições; ver 2.7
│   └── check_architecture.py   # regra de dependência (também roda como teste)
├── engine/                     # DISTRIBUIÇÃO: scraper-engine · IMPORT: scraper_engine
│   ├── pyproject.toml
│   ├── src/scraper_engine/
│   │   ├── spec/               # modelos Pydantic da fonte e da vertical, carga YAML
│   │   ├── fetch/              # Fetcher (Protocol), CurlCffiFetcher, FakeFetcher, throttle, robots
│   │   ├── extract/            # css.py, rsc_json.py, embedded_json.py, json_api.py
│   │   ├── normalize/          # registro de normalizadores nomeados (money_br, area_m2, int_first...)
│   │   ├── paginate.py
│   │   ├── pipeline.py         # Pipeline: fetch -> extract -> normalize -> postprocess
│   │   ├── result.py           # RunResult: itens, estatísticas, erros (M9)
│   │   ├── output/jsonl.py
│   │   ├── plugins/            # registro por entry points; geo_br opcional (M11)
│   │   ├── logging.py          # logging padrão com saída JSON
│   │   ├── cli.py              # comando `scrape`
│   │   └── py.typed
│   └── tests/
│       ├── unit/
│       └── fixtures/toy/       # mini-vertical de brinquedo (ex.: livros) que prova o agnosticismo
├── platform/                   # DISTRIBUIÇÃO: scraper-platform · IMPORT: scraper_platform
│   ├── pyproject.toml
│   ├── src/scraper_platform/
│   │   ├── settings.py         # pydantic-settings (env + .env)
│   │   ├── db/                 # conexão, runner de migrações
│   │   ├── migrations/         # 0001_init.sql, 0002_*.sql ... + tabela schema_version
│   │   ├── store/              # repositórios (monitoramentos, anuncios, marcas, verificacoes)
│   │   ├── scheduling/         # MonitoramentoScheduler, limite por fonte
│   │   ├── notifications/      # NotificationChannel, WebPushChannel
│   │   ├── verticals.py        # descoberta de verticais por entry points
│   │   ├── api/                # create_app(settings), routers/, auth.py, schemas/
│   │   └── cli.py              # serve, migrate, gen-vapid, gen-token, run-watch
│   └── tests/                  # usa a vertical de brinquedo, não a de imóveis
├── verticals/
│   └── imoveis/                # DISTRIBUIÇÃO: scraper-imoveis-vertical · IMPORT: scraper_imoveis
│       ├── pyproject.toml
│       ├── src/scraper_imoveis/
│       │   ├── vertical.yaml   # parâmetros de busca, campos, mapa de atributos, extensões
│       │   ├── sources/
│       │   │   └── olx-imoveis.yaml
│       │   ├── postprocess.py  # finalidade, preco_venda/preco_aluguel, total_mensal, filtros D20
│       │   └── data/           # (opcional) municipios
│       └── tests/
│           ├── fixtures/olx/<caso>/{page.html|payload.json, meta.json, expected.jsonl}
│           ├── test_golden.py
│           └── live/           # marcados `live`, nunca no CI
├── tests/
│   └── e2e/                    # engine + vertical imoveis + plataforma, com FakeFetcher
└── web/                        # ver seção 3
```

**Nomes de distribuição e de import são decisões minhas, não do usuário** (o nome do repositório, `Scraper-Imoveis`, é a única decisão registrada). Se `scraper-engine` já existir no PyPI e a ideia for publicar, conferir antes [NV: não pesquisei o PyPI por esses nomes].

**Onde fica a geografia do Brasil (M11).** Duas opções: (a) módulo `plugins/geo_br.py` dentro do engine, importado só se a spec o pedir; (b) pacote próprio `plugins/geo-br/`. Recomendo (a) no MVP (só Brasil, custo menor) com o teste de arquitetura garantindo que nada do núcleo o importe. **[DECISÃO]** menor.

### 2.2 `pyproject.toml` de cada pacote (esboços)

Raiz (ponto de composição: instala os três, concentra ferramentas). Estrutura baseada na documentação do uv [V]; `[dependency-groups]` é recurso do uv/PEP 735 [NV: confirmar a sintaxe na versão instalada].

```toml
[project]
name = "scraper-imoveis"
version = "0.0.0"
requires-python = ">=3.11"
dependencies = ["scraper-engine", "scraper-platform", "scraper-imoveis-vertical"]

[tool.uv.sources]
scraper-engine = { workspace = true }
scraper-platform = { workspace = true }
scraper-imoveis-vertical = { workspace = true }

[tool.uv.workspace]
members = ["engine", "platform", "verticals/*"]

[dependency-groups]
dev = ["pytest>=9", "pytest-asyncio>=1.5", "ruff", "mypy", "httpx", "types-PyYAML"]

[tool.pytest.ini_options]
asyncio_mode = "auto"
addopts = "-ra -m 'not live'"
markers = ["live: faz requisições reais; só local e manual"]
testpaths = ["engine/tests", "platform/tests", "verticals", "tests"]

[tool.ruff]
line-length = 100
target-version = "py311"
[tool.ruff.lint]
select = ["E", "F", "I", "B", "UP", "ASYNC", "S", "T20"]   # T20 proíbe print

# mypy: rodado em dois comandos (ver 2.7); `strict` não vai em seção por módulo [NV]
[tool.mypy]
python_version = "3.11"
```

`engine/pyproject.toml` (sem dependência de plataforma nem de vertical):

```toml
[project]
name = "scraper-engine"
version = "0.1.0"
requires-python = ">=3.11"
dependencies = [
  "curl_cffi==0.17.0",     # versão fixada (requisito não funcional do PRD)
  "pydantic>=2.14,<3",
  "pyyaml>=6",             # ruamel.yaml se houver reescrita automática preservando comentários (D14)
  "selectolax>=1",         # ou beautifulsoup4/lxml: decidir no slice 2
  "jsonpath-ng>=1.17",     # ou implementação mínima própria de path pontilhado (as PoCs usam "images.0.original")
  "typer>=0.29",           # CLI [NV: pode bastar argparse]
]
[project.scripts]
scrape = "scraper_engine.cli:main"
[project.entry-points."scraper_engine.normalizers"]
# verticais registram normalizadores/pós-processadores aqui
[build-system]
requires = ["hatchling"]       # [NV: back-end de build ainda não escolhido; uv_build também serve]
build-backend = "hatchling.build"
```

`platform/pyproject.toml`:

```toml
[project]
name = "scraper-platform"
version = "0.1.0"
requires-python = ">=3.11"
dependencies = [
  "scraper-engine",
  "fastapi>=0.165", "uvicorn>=0.55", "pydantic-settings>=2.16",
  "apscheduler>=3.11,<4",          # 4.x só existe em alfa no PyPI [V]
  "pywebpush>=2.5",                # MPL-2.0 [V]
  "cryptography",
]
[tool.uv.sources]
scraper-engine = { workspace = true }
[project.scripts]
scraper-platform = "scraper_platform.cli:main"
```

`verticals/imoveis/pyproject.toml`:

```toml
[project]
name = "scraper-imoveis-vertical"
version = "0.1.0"
requires-python = ">=3.11"
dependencies = ["scraper-engine"]
[tool.uv.sources]
scraper-engine = { workspace = true }
[project.entry-points."scraper_platform.verticals"]
imoveis = "scraper_imoveis:vertical"
[project.entry-points."scraper_engine.postprocessors"]
imoveis = "scraper_imoveis.postprocess:register"
```

### 2.3 Regra de dependência e como fazê-la valer

```
engine  <-  verticals/*        (verticais dependem do engine)
engine  <-  platform           (a plataforma depende do engine)
platform -/-> verticals        (a plataforma NÃO importa verticais; descobre por entry points)
engine  -/-> platform, verticals
verticals -/-> platform
```

- **Por que entry points e não importação direta.** O requisito é "plataforma depende do engine", e a prova de que a plataforma é agnóstica é rodá-la com uma vertical de brinquedo. A composição (quais verticais existem) fica na raiz do workspace e na imagem Docker.
- **O que a vertical diz à plataforma sem depender dela.** O `vertical.yaml` tem uma seção reservada (por exemplo `x-platform:`) que o engine **ignora** e a plataforma valida com os próprios modelos: textos de notificação (I12), dicas de interface, colunas da lista, filtros de pós-processamento. Assim a vertical não importa tipos da plataforma. Proposta de desenho, [NV] até o slice 6.
- **uv não isola dependências:** a documentação diz que o uv não impede um membro de importar o que outro declarou [V: página de workspaces]. Por isso:
  1. `scripts/check_architecture.py` percorre os `.py` com `ast` e falha se `scraper_engine` importar `scraper_platform` ou `scraper_imoveis`, ou se `scraper_imoveis` importar `scraper_platform`, ou se `scraper_platform` importar `scraper_imoveis`. Também roda como teste em `tests/`.
  2. Job de CI "engine isolado": instalar só o engine (`uv sync --package scraper-engine`, [NV: confirmar que isola o ambiente]) e rodar `pytest engine/tests`. Se o engine importar algo de fora, o teste quebra.

### 2.4 Onde ficam specs, fixtures e golden files

| Item | Local | Observação |
| --- | --- | --- |
| Spec de fonte (YAML) | `verticals/imoveis/src/scraper_imoveis/sources/olx-imoveis.yaml` (empacotada) | Base: `poc2/olx-imoveis.yaml`. O CLI aceita caminho arbitrário (`--spec`); variável `IMOVEIS_SPEC_DIRS` adiciona diretórios editáveis fora do pacote |
| Vertical | `verticals/imoveis/src/scraper_imoveis/vertical.yaml` | Parâmetros, campos, mapa de atributos, extensões `x-*` |
| Fixtures do engine | `engine/tests/fixtures/toy/` | HTML pequeno e sintético de uma vertical de brinquedo: **prova** que o engine não conhece imóveis |
| Fixtures reais da OLX | `verticals/imoveis/tests/fixtures/olx/<caso>/` | `meta.json` (URL pedida, URL final, data, perfil, versão do `curl_cffi`), `page.html` ou `payload.json`, `expected.jsonl` |
| Golden files | `expected.jsonl` ao lado da fixture | Saída do `scrape` com relógio injetado (sem `coletado_em` real), campos em ordem estável. Atualização explícita: `UPDATE_GOLDEN=1 pytest` (mecanismo próprio, ~20 linhas) |
| Casos iniciais | os 9 já existentes: `poc1/fixtures/{A,B,C,D}`, `poc3/fixtures/{aluguel_apartamentos, venda_apartamentos, venda_casas, venda_geral, venda_terrenos}` com as saídas de `poc2/out/*.jsonl` como ponto de partida | `B` repete `A` (mesmo perfil, mesmo conteúdo) e `venda_terrenos` repete `venda_geral` [V: PoC-3 e tamanhos dos `.jsonl` iguais]; manter só um de cada par |

**Tamanho e conteúdo [V]:** as 9 páginas somam 8,8 MB (cerca de 1 MB cada). Cada uma contém dados de terceiros (anúncios reais com título, imagens, localização, indicação de anunciante profissional). Em repositório **público** isso levanta dúvida de direitos e de dados pessoais [NV: parecer jurídico não feito]. Opções, **[DECISÃO]**: (a) guardar só o `payload.json` reduzido (array `ads`, sem campos de vendedor), uns 100 KB por caso; (b) Git LFS; (c) fixtures fora do repositório, baixadas por script e ignoradas pelo Git, com CI usando só fixtures sintéticas. Recomendo (a) para os golden e manter as páginas completas só na máquina local. O extrator `rsc_json` precisa então ser testado também contra o HTML completo localmente (teste marcado `local_fixtures`).

### 2.5 Testes por camada

| Camada | Local | O que prova | Rede |
| --- | --- | --- | --- |
| Engine unitário | `engine/tests/unit/` | normalizadores, builder de URL, paginação, extratores, throttle (relógio falso), `robots_policy` | não |
| Engine contra vertical de brinquedo | `engine/tests/` | agnosticismo: pipeline completo com `FakeFetcher` e spec de brinquedo | não |
| Vertical (golden) | `verticals/imoveis/tests/test_golden.py` | spec da OLX + fixtures = `expected.jsonl`; metas do PRD (por exemplo área, quartos e vagas em pelo menos 90% dos cards) | não |
| Plataforma | `platform/tests/` | store, migrações (banco novo e atualização), scheduler (fakes, padrão do `test_scheduler.py`), API (`TestClient`, token, CORS), notificações com canal falso | não |
| End-to-end | `tests/e2e/` | spec real da OLX + store + API, com `FakeFetcher` servindo fixtures | não |
| Arquitetura | `tests/test_architecture.py` | regra de dependência | não |
| Front | `web/src/**/*.test.ts(x)` (Vitest) | `proximidade`, `SchemaForm`, cliente da API, `FiltroLocalidade` | não |
| Ao vivo | `verticals/imoveis/tests/live/` (`-m live`) | a OLX ainda responde e o payload ainda tem o formato esperado | **sim; só local, manual** |

### 2.6 Scripts de CLI, configuração e `.env`

> **Nota (2026-12-11):** na S7 o comando `scraper-platform` tem `migrar`, `sincronizar` e `agendador` (D108 item 8; detalhes na D110); `serve` fica para a S8. `gen-vapid`, `gen-token` e `run-watch` não foram decididos.

> **Nota (2026-12-12):** na S8 entram `servir` (no lugar de `serve`) e `gerar-token` (D112 item 11); o agendador roda dentro do `servir` quando `IMOVEIS_SCHEDULER_ENABLED=true`, ou sozinho pelo comando `agendador` (D111). Não há `pydantic-settings` nem leitura de `.env` (D110, D112 item 1). `parametros_json` é um objeto (D77), não uma lista de blocos.

> **Nota (2026-12-14, S11):** a fatia 11 segue a D125: um só serviço, com a API servindo o front na mesma origem (o esboço de dois serviços da seção 2.7 fica superado).

> **Nota (2026-12-13, S10):** a fatia 10 segue a D124: a tabela é a `push_assinatura` da migração, sem `kind`; textos num `notificacao.yaml` da vertical; deep-link `/?monitoramento={id}`.

> **Nota (2026-12-12, S9):** o front segue D114 e D115: dicas `x-ui` no modelo da vertical (não em `uiHints.ts` do front); sem `uf_multi`; push só na S10; versões de React, Mantine e TypeScript são as do lock (D33, D43), não as da tabela deste estudo; `search_params`, `compra` e `comercial` foram superados por D77, D79 e D92.

- **`scrape`** (engine; M12): `scrape --spec <arquivo.yaml> --params <arquivo.json|-> [--max-pages N] [--debug-html DIR]`. JSONL em stdout, logs JSON e estatísticas em stderr, código de saída 0 (ok), 1 (falha total), 2 (parcial) conforme a análise inicial [V: seção "Design proposto" item 7].
- **`scraper-platform`** (plataforma): `serve` (uvicorn com **um** worker), `migrate`, `gen-vapid`, `gen-token`, `run-watch <id>` (uma execução única de um monitoramento, no lugar do `main.py` antigo).
- **Configuração:** `pydantic-settings` lê variáveis de ambiente e `.env`. Prefixo sugerido `IMOVEIS_`.

`.env.example`:

```dotenv
# Servidor (D11: nada fixo em localhost)
IMOVEIS_HOST=127.0.0.1
IMOVEIS_PORT=8000
IMOVEIS_CORS_ORIGINS=http://localhost:5173,http://127.0.0.1:5173
IMOVEIS_API_TOKEN=                     # gerado por `scraper-platform gen-token`; obrigatório
IMOVEIS_DB_PATH=./data/imoveis.db
IMOVEIS_TZ=America/Sao_Paulo
IMOVEIS_SCHEDULER_ENABLED=true         # false para rodar só a API (um único processo agenda)
IMOVEIS_SPEC_DIRS=                     # diretórios extras de specs, separados por vírgula
# Web Push
IMOVEIS_VAPID_PRIVATE_KEY=
IMOVEIS_VAPID_SUBJECT=mailto:voce@exemplo.com
# Motor
IMOVEIS_FETCH_PROFILE=chrome110        # padrão do Busca-rodas e das PoCs; a PoC-1 passou também com `chrome`
```

### 2.7 CI (GitHub Actions) e docker-compose

**Decisão de CI:** o job de testes ao vivo **não existe** no GitHub Actions. Os runners usam IPs de datacenter, fora do cenário validado (IP residencial, D10), e o tráfego contra a OLX ficaria visível e recorrente [NV: comportamento da OLX com IPs de datacenter]. O teste ao vivo roda na máquina do usuário.

`.github/workflows/ci.yml` (esboço; fixar as actions por SHA ao criar, como no exemplo da documentação do uv, que usa `actions/checkout` v7.0.1 e `astral-sh/setup-uv` v10.4.0 [V: página do guia do uv]):

```yaml
name: ci
on: { push: { branches: [main] }, pull_request: {} }
permissions: { contents: read }
concurrency: { group: ci-${{ github.ref }}, cancel-in-progress: true }

jobs:
  lint:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@<sha>        # v7.x
      - uses: astral-sh/setup-uv@<sha>      # v10.x
        with: { enable-cache: true, python-version: "3.12" }
      - run: uv sync --locked --dev
      - run: uv run ruff check .
      - run: uv run ruff format --check .

  typecheck:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@<sha>
      - uses: astral-sh/setup-uv@<sha>
        with: { enable-cache: true, python-version: "3.12" }
      - run: uv sync --locked --dev
      - run: uv run mypy --strict engine/src          # estrito só no motor (D15)
      - run: uv run mypy platform/src verticals/imoveis/src

  test:
    runs-on: ubuntu-latest
    strategy:
      fail-fast: false
      matrix: { python-version: ["3.11", "3.12", "3.13", "3.14"] }
    steps:
      - uses: actions/checkout@<sha>
      - uses: astral-sh/setup-uv@<sha>
        with: { enable-cache: true, python-version: "${{ matrix.python-version }}" }
      - run: uv sync --locked --dev
      - run: uv run pytest -m "not live"

  engine-isolated:                                   # prova que o engine não depende do resto
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@<sha>
      - uses: astral-sh/setup-uv@<sha>
        with: { enable-cache: true, python-version: "3.12" }
      - run: uv sync --locked --package scraper-engine --dev    # [NV] confirmar flags
      - run: uv run --no-sync pytest engine/tests

  web:
    runs-on: ubuntu-latest
    defaults: { run: { working-directory: web } }
    steps:
      - uses: actions/checkout@<sha>
      - uses: actions/setup-node@<sha>
        with: { node-version: "22", cache: npm, cache-dependency-path: web/package-lock.json }
      - run: npm ci
      - run: npm run lint && npx tsc --noEmit && npm test -- --run && npm run build
```

Notas: a matriz 3.11 a 3.14 reflete as versões suportadas em 2026-12-04 (3.10 em fim de vida, 3.11 a 3.14 ativas; 3.15 listada como em desenvolvimento de correções [V: devguide]). Adicionar 3.15 quando as dependências binárias (`curl_cffi`) publicarem rodas [NV]. Versão de Node 22 é escolha minha [NV: verificar a LTS vigente].

`docker-compose.yml` (esboço):

```yaml
services:
  api:
    build: { context: ., dockerfile: docker/platform.Dockerfile }
    env_file: .env
    environment: { IMOVEIS_HOST: 0.0.0.0, IMOVEIS_DB_PATH: /data/imoveis.db }
    volumes: [ "imoveis-data:/data" ]      # volume nomeado: SQLite em WAL em bind mount do Windows é arriscado [NV]
    ports: [ "127.0.0.1:8000:8000" ]       # só loopback por padrão; abrir é decisão do D11
    command: ["scraper-platform", "serve"] # UM worker: o scheduler vive no processo
    restart: unless-stopped
  web:
    build: { context: ., dockerfile: docker/web.Dockerfile }
    ports: [ "127.0.0.1:5173:80" ]
    depends_on: [ api ]
volumes: { imoveis-data: {} }
```

Dois pontos: (1) o front servido por `nginx` ou pelo FastAPI **no mesmo origem** que a API elimina CORS e o aviso de conteúdo misto; (2) as portas em `127.0.0.1` mantêm D11 (acesso remoto adiado).

---

## 3. Front PWA (`web/`)

### 3.1 Organização

```
web/
├── package.json  tsconfig.json  vite.config.ts  eslint.config.js  index.html
├── public/
│   ├── favicon.svg
│   ├── icons/{icon-192.png, icon-512.png, maskable-512.png}
│   └── config.json                 # {"apiUrl": ""}  configuração em tempo de execução
└── src/
    ├── main.tsx  theme.ts  App.tsx  routes.tsx
    ├── api/            client.ts (URL + token + erros), types.gen.ts (do OpenAPI), monitoramentos.ts, ofertas.ts, verticais.ts, push.ts
    ├── auth/           TokenGate.tsx, storage.ts
    ├── schema/         SchemaForm.tsx, uiHints.ts, widgets/{UfMulti, MunicipioSelect, FaixaPreco, FaixaNumero, Enum}.tsx
    ├── features/       monitoramentos/, ofertas/, busca/, notificacoes/, configuracoes/
    ├── geo/            proximidade.ts (+teste), localidades.ts, useMunicipios.ts, data/municipios.json
    ├── pwa/            sw.ts, register.ts, InstallPrompt.tsx
    └── utils/          formatters.ts
```

**Versões.** Hoje o Busca-rodas usa React 18, Vite 4 e Mantine 8.3 [V]. Os registros do npm em 2026-12-04 trazem React 19.3.1, Vite 8.4.1, Mantine 9.9.0, `vite-plugin-pwa` 2.0.0, Vitest 5.1.2 [V]. Subir três majors de uma vez ao portar código escrito para Mantine 8 é um risco real de regressão visual [NV: lista de quebras do Mantine 9 não lida]. Recomendo fixar no bootstrap as versões que o `npm install` resolver, **portar com Mantine 8.x primeiro se o upgrade atrasar**, e tratar a migração como issue separada. **[DECISÃO]** menor: npm (como hoje) ou pnpm; sem workspace JS, pois só há um pacote.

### 3.2 PWA: manifesto e service worker

- **Plugin:** `vite-plugin-pwa` com `strategies: 'injectManifest'` (`srcDir: 'src'`, `filename: 'sw.ts'`), que permite escrever o service worker próprio e injetar a lista de precache; a documentação mostra só o esqueleto com `precacheAndRoute(self.__WB_MANIFEST)` e **não** cobre `push` nem `notificationclick` [V: página `inject-manifest`]. Esses handlers vêm do `sw.js` atual.
- **Manifesto** (gerado pelo plugin): `name`, `short_name`, `lang: "pt-BR"`, `start_url: "/"`, `scope: "/"`, `display: "standalone"`, `theme_color`, `background_color`, ícones 192, 512 e maskable. No iOS e iPadOS 16.4+, o Web Push exige que o app esteja na Tela de Início, o manifesto com `display` `standalone` ou `fullscreen`, e que o pedido de permissão venha de um gesto do usuário (um botão) [V: WebKit, "Web Push for Web Apps on iOS and iPadOS"]. O `NotificationSettings` atual já pede a permissão por clique.
- **Contexto seguro:** service workers só se registram em contexto seguro; `localhost` e `127.0.0.1` contam como seguros [V: MDN Secure Contexts]. Consequência para D11: **web local funciona sem HTTPS; abrir o app no celular por `http://IP-do-PC:5173` não registra service worker nem push.** O acesso remoto exigirá HTTPS (Tailscale, Cloudflare Tunnel ou proxy com certificado: [NV: detalhes de cada um não verificados neste estudo]). A MDN não confirmou a Push API nessa página; o requisito de contexto seguro para push é [NV], mas é consequência do service worker.
- **Página de abertura offline:** com precache do shell e `NetworkFirst` para a API, o app abre sem rede e mostra "sem conexão"; cache de dados da API é opcional [NV: escolha de estratégia a validar].

### 3.3 O que reaproveitar do `sw.js` e do `NotificationSettings`

| Parte do `sw.js` atual [V] | Destino |
| --- | --- |
| Evento `push`: lê `event.data.json()` e chama `showNotification(title, {body, icon, badge, data, actions, requireInteraction, tag})` | **Manter** o formato do payload (`title`, `body`, `data.url`, `data.type`). Trocar ícone e `badge` pelos novos; **`tag` por monitoramento** (`tag: 'mon-'+id`) em vez de `'new-offers'` fixo, que faz uma notificação substituir a outra; reavaliar `requireInteraction: true` (em celular costuma incomodar) |
| `notificationclick`: foca janela aberta e navega para `data.url`, ou abre nova | **Manter a lógica**; trocar `client.url.includes('localhost:5173')` por comparação com `self.location.origin` |
| `sync` + `syncNotificationSubscription` + IndexedDB `buscador-veiculos` | **Descartar**: faz `fetch` para `http://localhost:8000` sem token; a re-inscrição é feita no app (`getSubscriptionStatus` já detecta chave VAPID diferente e refaz) |
| `install`/`activate` com `skipWaiting` e `clients.claim` | Manter (com `registerType: 'autoUpdate'` o plugin pede isso [V: página inject-manifest]) |
| Ausência de manifesto, de cache e de `fetch` | Resolvido pelo plugin |

`NotificationSettings.jsx` e `notificationService.js` migram quase inteiros: o fluxo (suporte, permissão, assinar, cancelar, testar) está certo. Mudanças: chave VAPID pública vem de `GET /notifications/vapid-public-key`; chamadas passam pelo cliente da API (com token); textos sem referência a veículos.

### 3.4 Cliente da API com URL configurável e autenticação por token

Ordem de resolução da URL base (cada nível sobrepõe o seguinte):

1. valor salvo pelo usuário em Configurações (`localStorage`);
2. `/config.json` servido junto do front (editável sem rebuild);
3. `import.meta.env.VITE_API_URL` (build);
4. mesma origem (string vazia). **Padrão recomendado**, porque evita CORS e o bloqueio de conteúdo misto quando a página for HTTPS e a API também.

Token: cabeçalho `Authorization: Bearer <token>`, guardado em `localStorage`. Primeira execução mostra o `TokenGate` (URL da API + token). Resposta 401 volta ao gate. Em uso pessoal, o risco de XSS em `localStorage` é aceitável [julgamento meu; **[DECISÃO]** se o usuário preferir cookie `HttpOnly`, o que muda o desenho de CORS]. O servidor compara com `secrets.compare_digest`, deixa `/health` aberto, e **protege ou desativa `/docs` e `/openapi.json`** quando exposto fora do loopback. Hoje, nos 3 serviços do front, `API_BASE` é repetido com `localhost:8000` como padrão [V], e a API não tem autenticação [V: nenhum `Depends`/token em `api.py`]; os dois pontos viram um único módulo.

Tipos: gerar `types.gen.ts` a partir do OpenAPI do FastAPI (por exemplo com `openapi-typescript`) [NV: ferramenta não avaliada]. Evita o desvio manual que hoje existe entre front e back (por exemplo `REGIOES` duplicada).

### 3.5 Formulário de monitoramento dirigido por schema da vertical

**Contrato.** `GET /verticais` lista as verticais instaladas; `GET /verticais/{id}/schema` devolve um JSON Schema dos parâmetros de busca (gerado com `model_json_schema()` do Pydantic, que é a mesma validação do servidor [NV: confirmar saída para campos opcionais e enums]) mais dicas de interface na seção `x-platform`/`x-ui`:

```yaml
# vertical.yaml (trecho ilustrativo; formato a fixar no slice 3)
search_params:
  finalidade:  { type: enum, values: [aluguel, compra], required: true, ui: { widget: segmented } }
  tipo:        { type: enum, values: [apartamento, casa, terreno, comercial], ui: { widget: multiselect } }
  localizacao: { type: object, ui: { widget: uf_multi_e_municipio } }   # D20: filtro aplicado após a extração
  preco:       { type: money_range, ui: { widget: faixa_preco, label_from: finalidade } }
  quartos_min: { type: int }
  area_min_m2: { type: number }
  vagas_min:   { type: int }
```

**O que o front faz.** `SchemaForm` percorre os campos e escolhe o widget por `ui.widget` e, na falta, pelo tipo. Cobre `enum`, número, faixa numérica e booleano com os componentes do Mantine; dois widgets vêm do Busca-rodas.

| Peça do Busca-rodas | Reaproveitamento |
| --- | --- |
| `FiltroLocalidade` (regiões e estados em checkboxes) | Vira o widget `uf_multi`. Lógica de conjunto como está; casca em Mantine |
| `SeletorMinhaCidade` + `useMunicipios` + `municipios.json` | Widget `municipio` (cidade de referência para a cor de distância) |
| `MonitoramentoForm` — campos título, frequência (`FREQUENCIAS`), hora do diário, notificar, cidade de referência, validação, estados de envio/erro | **Mantém** o esqueleto e as regras (hora só aparece se `diario`; `referencia: null` limpa no servidor); troca só o bloco de parâmetros |
| `ParametrosEditor` (tabela com uma linha por modelo, "+ Parâmetro") | Descartado como componente, mas a **ideia de "pacote de parâmetros"** (vários blocos por monitoramento) fica: `parametros_json` é uma lista de blocos validados pelo schema |
| `limparParametros` | Vira "limpar valores vazios segundo o schema" |

Alternativa: `@rjsf/core` + `@rjsf/mantine` (Apache-2.0, 6.11.1 no npm [V]). Evita escrever o renderizador, mas traz um modelo de formulário próprio e estilo a ajustar; como os tipos de campo da vertical são poucos e dois widgets são específicos do Brasil, recomendo o renderizador próprio (~200 linhas). **[DECISÃO]** menor, reversível.

### 3.6 PWA ou app nativo: decisão em aberto, o que muda

| Aspecto | PWA (recomendado) | App nativo (por exemplo Capacitor sobre o mesmo `web/`) |
| --- | --- | --- |
| Código | `web/` como descrito | `web/` reaproveitado dentro de um contêiner nativo; projetos Android e iOS a manter |
| Push | Web Push/VAPID (já existe no Busca-rodas); iOS 16.4+ exige instalar na Tela de Início [V] | Canal diferente (FCM no Android, APNs no iOS) [NV]: o servidor precisa de um segundo `NotificationChannel` |
| Distribuição | URL; atualização por deploy | Lojas ou instalação manual; conta de desenvolvedor da Apple para iOS [NV: custo e regras não verificados] |
| Scraping no aparelho | Não (D9) | Não é necessário (D9 tirou a necessidade); a vantagem de HTTP nativo sem CORS não importa, pois a API do servidor é o único backend |
| O que muda no servidor | nada | tabela `push_subscription` com coluna `kind` (`webpush`, `fcm`), interface `NotificationChannel`, credenciais do FCM |
| Custo de adiar a decisão | Baixo se `NotificationChannel` e `push_subscription.kind` existirem desde o início (custo de poucas linhas) | — |

Recomendação: PWA, **[DECISÃO do usuário]**, com a interface de canal no servidor desde o dia 1.

---

## 4. Licença

### 4.1 Licenças das dependências (registro do PyPI e do npm, 2026-12-04) [V]

| Dependência | Versão atual | Licença |
| --- | --- | --- |
| curl_cffi | 0.17.0 | MIT (o que ele empacota de binários, como curl-impersonate e BoringSSL, tem licenças próprias: [NV, não verificado]) |
| FastAPI / Pydantic / pydantic-settings | 0.165.1 / 2.14.4 / 2.16.4 | MIT |
| Uvicorn | 0.55.0 | BSD-3-Clause |
| APScheduler | 3.11.3 | MIT |
| pywebpush (e py-vapid) | 2.5.0 (1.9.6) | **MPL-2.0** |
| cryptography | 51.0.1 | Apache-2.0 OR BSD-3-Clause |
| aiohttp | 3.14.5 | Apache-2.0 AND MIT |
| PyYAML / ruamel.yaml | 6.0.4 / 0.19.1 | MIT |
| selectolax / lxml / beautifulsoup4 | 1.0.2 / 6.2.1 / 4.15.0 | MIT / BSD-3-Clause / MIT |
| jsonpath-ng | 1.17.0 | Apache-2.0 |
| Typer / httpx | 0.29.3 / 0.29.0 | MIT / BSD-3-Clause |
| pytest / pytest-asyncio / ruff / mypy / uv | 9.2.0 / 1.5.0 / 0.17.6 / 2.4.1 / 0.13.13 | MIT / Apache-2.0 / MIT / MIT / MIT OR Apache-2.0 |
| React / React DOM / Vite / `@vitejs/plugin-react` | 19.3.1 / 19.3.1 / 8.4.1 / 6.3.1 | MIT |
| Mantine (`core`, `hooks`, `form`) | 9.9.0 | MIT |
| vite-plugin-pwa / workbox | 2.0.0 / 7.4.1 | MIT |
| Vitest / TanStack Query / zod / ajv | 5.1.2 / 5.108.4 / 4.6.7 / 8.20.0 | MIT |
| TypeScript | 7.0.2 | Apache-2.0 |
| `@rjsf/core`, `@rjsf/mantine` | 6.11.1 | Apache-2.0 |

Único copyleft entre as dependências do produto: **pywebpush e py-vapid, MPL-2.0** (copyleft fraco, por arquivo). Pela FAQ da Mozilla: uso próprio ou interno não gera obrigação; ao distribuir executáveis com código MPL **não modificado**, é preciso informar onde obter o código-fonte desse código, e o resto pode ter licença livre desde que não restrinja os direitos sobre o código MPL [V: FAQ MPL 2.0]. Para um projeto que só **depende** do pacote, isso é compatível com MIT, Apache-2.0 ou GPL.

### 4.2 Comparação

| Critério | MIT | Apache-2.0 | GPL-3.0 | AGPL-3.0 |
| --- | --- | --- | --- | --- |
| Reuso do motor em outros projetos (inclusive fechados) | Livre | Livre | Obriga a abrir o derivado distribuído | Idem, e também derivados oferecidos por rede |
| Concessão de patente e término em litígio | Silencioso | **Explícita** | Explícita | Explícita |
| Aviso de atribuição | Texto da licença | Licença + arquivo `NOTICE` | Aviso de direitos autorais | Idem |
| Compatível com as dependências acima | Sim | Sim | Sim: Apache-2.0 pode entrar em projeto GPLv3 (o inverso não) [V: ASF]; MPL-2.0 só pela cláusula de "Larger Work" (Seção 3.3) [V: FAQ MPL] | Como GPLv3. A FAQ da MPL e a página da ASF **não tratam AGPL**; a compatibilidade com Apache-2.0/MPL-2.0 é [NV] |
| Continuidade com o Busca-rodas | Troca de licença | **Mesma licença** (o `LICENSE` do Busca-rodas é o texto da Apache-2.0 [V]) | Troca | Troca |
| Efeito para uso pessoal local | Nenhum | Nenhum | Quase nenhum | A Seção 13 (uso por rede) só pesa se alguém hospedar uma versão modificada como serviço: [NV, não consegui abrir o texto da licença nesta sessão: `gnu.org` deu timeout] |
| Adoção e contribuições por terceiros | Máxima | Alta | Menor | Menor |
| Redação | Curta | Longa | Longa | Longa |

Observações:

- **A licença do código não resolve o risco jurídico do scraping** (Termos de Uso e `robots.txt` da OLX, D6 e D17). Nenhuma delas dá permissão sobre o conteúdo de terceiros; as fixtures reais são um tema à parte (2.4). O aviso de isenção de garantia existe em todas.
- **Direitos sobre o código portado.** O histórico do Busca-rodas tem duas identidades de autor, ambas ligadas à conta `Gjomesquita` [V: `git shortlog`, e-mail `noreply` com esse nome]. Se for tudo do mesmo titular, ele pode licenciar o código portado como quiser; qualquer contribuição de terceiros ao Busca-rodas mudaria isso [NV: não verifiquei o histórico de PRs externas, `git shortlog` mostra só dois autores]. Se o novo repositório for Apache-2.0, a portagem é direta.
- **Código gerado por IA e licença:** não pesquisado [NV].

### 4.3 Recomendação

**Apache-2.0** para o repositório inteiro: mesma licença do Busca-rodas, concessão explícita de patente, permite reuso livre do motor (objetivo 2 do PRD: "utilizável sozinho"), e todas as dependências listadas são compatíveis com ela. **MIT** é a alternativa válida se a preferência for simplicidade e brevidade; **GPL/AGPL** só fazem sentido se a meta for impedir forks fechados, o que não consta nos objetivos. **[DECISÃO DO USUÁRIO]**, e é pré-requisito do slice 0 (precisa de `LICENSE`, `NOTICE` e o campo `license` nos `pyproject.toml`). Este parecer não é aconselhamento jurídico.

---

## 5. Plano de bootstrap e ordem de implementação

Cada fatia entrega algo executável e termina com CI verde. Os números 4 a 10 acompanham a ordem sugerida na tarefa, com as fatias 3 e 5 acrescentadas.

| Fatia | Entrega | Critério de pronto |
| --- | --- | --- |
| **0. Decisões e repositório** | licença, nomes de pacote, política de fixtures, `LICENSE`/`NOTICE`, protocolo de `docs/` | Decisões registradas em `docs/decisoes/`; repositório criado (somente pelo usuário) com `main` protegida |
| **1. Esqueleto + CI verde** | workspace uv, 3 pacotes vazios com `py.typed`, `ruff`, `mypy`, `pytest`, teste de arquitetura, `ci.yml`, `.env.example`, `web/` com Vite + Mantine + TypeScript que compila | `uv sync --locked` e `uv run pytest` passam do zero em máquina limpa; CI verde na matriz 3.11 a 3.14 e no job web; `check_architecture` falha ao se introduzir um import proibido (teste do teste) |
| **2. Engine mínimo + golden** | modelos Pydantic da spec e da vertical, `FakeFetcher`, extrator `rsc_json`, normalizadores (`money_br`, `area_m2`, `int_first`, `epoch_to_iso`, `str`), pipeline com estatísticas e erros, saída JSONL | A spec `poc2/olx-imoveis.yaml` (já com D19) roda contra as fixtures e reproduz os `expected.jsonl` byte a byte; 50 itens por página, 7 slots de publicidade descartados e **contados**, 0 erros de normalização; vertical de brinquedo passa; `mypy --strict` limpo no engine |
| **3. Vertical imóveis** | `vertical.yaml`, `sources/olx-imoveis.yaml`, pós-processador (`finalidade` pelo prefixo de `tipo_imovel`, `preco_venda`/`preco_aluguel`, `total_mensal` só em aluguel, condomínio `0` ≠ nulo, filtro de cidade/bairro D20) | Metas do PRD: área, quartos e vagas em pelo menos 90% dos cards de cada fixture; `total_mensal` ausente em venda; título nunca usado (teste que altera o título e confirma saída igual) |
| **4. CLI** | `scrape` com `--spec`, `--params`, códigos 0/1/2, logs JSON em stderr | `scrape --spec ... --params ...` com fixtures (via `--fetcher fake` ou variável de teste) imprime JSONL idêntico ao golden; teste e2e por subprocesso valida stdout limpo, stderr com estatísticas e os 3 códigos de saída; erro de rede/bloqueio **nunca** vira lista vazia com código 0 |
| **5. Fetch real e boas maneiras** | `CurlCffiFetcher` assíncrono, timeout, retry com backoff, paginação (`max_pages`, `stop_when`), `robots_policy` (`strict`/`ignore`, registrada no log), espaçamento por domínio (D16, desenho do S2) | Testes com relógio falso cobrem 429/403, `Retry-After`, disjuntor; **uma** verificação ao vivo manual, autorizada, com `-m live`, registra versão do `curl_cffi` e resultado em `docs/fontes/olx-imoveis.md` |
| **6. Plataforma: SQLite e monitoramento** | runner de migrações, `0001_init.sql` (modelo do S3), repositórios, `registrar_verificacao` com novidade, reaparição, histórico de preço, favoritos e exclusões escopados | Migração cria banco do zero e é idempotente; `schema_version` correto; testes derivados do comportamento dos 153 testes do Busca-rodas passam contra o novo store; execução de monitoramento com `FakeFetcher` grava verificação e novidades |
| **7. Agendamento** | `MonitoramentoScheduler` (APScheduler 3.x), restore da tabela, limite por fonte compartilhado (tabela de estado), filtro por vertical | Padrão de `test_scheduler.py` portado e verde; monitoramento pausado não executa; falha de uma fonte não afeta as outras; duas execuções simultâneas da mesma fonte são serializadas; segunda instância do processo não duplica jobs (flag `SCHEDULER_ENABLED`) |
| **8. API** | `create_app(settings)`, rotas de monitoramentos, ofertas, verificações, busca avulsa, `/verticais`, `/verticais/{id}/schema`, token, CORS configurável, host/porta | Sem token ou com token errado, 401 em tudo menos `/health`; CORS só para as origens configuradas; OpenAPI gerado; testes `TestClient` herméticos sem truque de `SQLITE_PATH` na importação |
| **9. Front PWA mínimo** | `TokenGate`, cliente da API, `SchemaForm`, lista e criação de monitoramento, lista de ofertas com cor de distância, manifesto e SW instalável | `npm run build` gera PWA instalável (Lighthouse/DevTools reconhece manifesto e SW [NV: ferramenta de verificação]); criar monitoramento de aluguel e de compra pelo formulário gerado do schema; URL da API trocável sem rebuild; Vitest cobre `proximidade`, `SchemaForm` e cliente |
| **10. Notificações** | `NotificationChannel`, `WebPushChannel`, `push_subscription` em tabela, chave VAPID pela API, textos por vertical, deep-link, `tag` por monitoramento | Novidade e queda de preço (I7) geram push no navegador; clique abre o monitoramento certo; inscrição morta (404/410) é removida; notificação de preço nulo não derruba o envio |
| **11. Empacotamento** | `docker-compose`, imagens, documentação de instalação, guia de acesso remoto (D11) como "adiado" | `docker compose up` sobe API + web em loopback com volume nomeado e sobrevive a reinício mantendo monitoramentos; README leva um usuário novo do zero ao primeiro monitoramento |

Ordem de dependências: 1 → 2 → (3, 4 em paralelo) → 5; 6 depende do S3 (modelo) e de 2; 7 depende de 6; 8 de 6 e 7; 9 de 8; 10 de 7 e 9; 11 por último.

### 5.1 Issues sugeridas para o GitHub (título e critério de aceite)

| # | Título | Critério de aceite |
| --- | --- | --- |
| 1 | Definir licença e registrar nomes de pacote | `LICENSE`, `NOTICE`, campo `license` nos `pyproject.toml` e ADR com a escolha do usuário |
| 2 | Criar o workspace uv com `engine`, `platform` e `verticals/imoveis` | `uv sync --locked` passa; `uv run python -c "import scraper_engine, scraper_platform, scraper_imoveis"` funciona; nenhum pacote chama-se `platform` |
| 3 | Configurar ruff, mypy e pytest na raiz | `ruff check`, `ruff format --check`, `mypy --strict engine/src` e `pytest` passam; `print` proibido por lint |
| 4 | Teste de arquitetura da regra de dependência | Falha ao adicionar import proibido; documentado em `CONTRIBUTING.md` |
| 5 | Workflow `ci.yml` (lint, typecheck, test em 3.11 a 3.14, engine isolado, web) | Todos os jobs verdes em um PR de teste; actions fixadas por SHA; cache do uv ativo |
| 6 | Esqueleto do `web/` (Vite, React, TypeScript, Mantine, Vitest) | `npm ci && npm run build && npm test` passam no CI |
| 7 | Modelos Pydantic da spec de fonte e da vertical | `poc2/olx-imoveis.yaml` valida; spec com `last_verified` como data; campos desconhecidos rejeitados; seção `x-*` ignorada pelo engine |
| 8 | `Fetcher` (Protocol) e `FakeFetcher` | Pipeline roda sem rede; `FakeFetcher` serve fixture por URL e simula status HTTP e atraso |
| 9 | Extrator `rsc_json` genérico | Extrai 57 itens brutos da fixture A; configurado só por `items_key` e `require`; falha explícita (erro, não lista vazia) se o marcador não existir |
| 10 | Normalizadores nomeados e tipos | Centavos preservados (`R$ 4.886` e `R$ 9.000,01`); condomínio `0` ≠ nulo; tabela de casos em teste |
| 11 | Pipeline com estatísticas e erros (M9, M10) | `RunResult` traz páginas, itens brutos, descartes por motivo, status HTTP; slot sem `listId` descartado e contado |
| 12 | Golden files das fixtures da OLX | 7 casos distintos (após remover duplicatas) reproduzem `expected.jsonl`; `UPDATE_GOLDEN=1` regrava; relógio injetado |
| 13 | Fixtures reduzidas e política de dados de terceiros | Decisão do usuário aplicada (payload reduzido, LFS ou local); nada de dados de vendedor no repositório |
| 14 | Vertical de brinquedo para provar o agnosticismo | Pipeline completo e plataforma rodam com ela; teste falha se o engine citar termos de imóveis |
| 15 | Vertical imóveis: finalidade, `preco_venda`/`preco_aluguel`, `total_mensal` | Venda sem `total_mensal`; aluguel com soma correta; divergência título versus total não afeta a saída |
| 16 | Filtro de cidade e bairro pós-extração (D20) | Fixtures com "estado inteiro" filtradas por cidade; item sem cidade tratado e contado |
| 17 | CLI `scrape` | Códigos 0, 1 e 2; stdout só JSONL; stderr com logs JSON; teste por subprocesso |
| 18 | Fetcher real com `curl_cffi`, timeout, retry e backoff | Testes com relógio falso; versão fixada; sem `requests` síncrono em `async` |
| 19 | Paginação com `max_pages` e `stop_when` | Testes com `FakeFetcher` de 3 páginas; para na página vazia ou repetida |
| 20 | `robots_policy` e espaçamento por domínio (D16) | `strict` bloqueia URL proibida; `ignore` executa e registra no log; atraso mínimo com jitter; 429 aumenta o atraso |
| 21 | Runner de migrações SQL e `schema_version` | Banco novo e banco com versão anterior chegam ao mesmo estado; backup `VACUUM INTO` antes de migrar |
| 22 | Modelo de dados da plataforma (modelo do S3) | Tabelas com `vertical`, `parametros_json`, histórico de preço, marcas escopadas; `ON DELETE CASCADE` testado |
| 23 | Registro de verificação com novidade e reaparição | Casos portados do Busca-rodas verdes (primeira execução sem novidade, reaparição desfaz exclusão, preço nulo) |
| 24 | Scheduler de monitoramentos (APScheduler 3.x) | Padrão de `test_scheduler.py` verde; restore da tabela; filtro por vertical (I10) |
| 25 | Limite por fonte compartilhado entre processos | Duas execuções simultâneas (dois processos) respeitam o espaçamento; estado em tabela |
| 26 | API: `create_app`, rotas de monitoramentos e ofertas | Testes herméticos; modelos Pydantic em todas as rotas; sem estado criado na importação |
| 27 | Autenticação por token e CORS configurável | 401 sem token; `compare_digest`; CORS por `IMOVEIS_CORS_ORIGINS`; `/docs` protegido ou desativado fora do loopback |
| 28 | Endpoint de schema da vertical | `/verticais/imoveis/schema` valida contra os parâmetros aceitos pelo servidor |
| 29 | Cliente da API com URL e token configuráveis | Ordem de resolução da URL testada; 401 leva ao `TokenGate`; nada de `localhost` no código |
| 30 | `SchemaForm` e widgets `uf_multi` e `municipio` | Formulário de aluguel e de compra gerado do schema; portar e testar `FiltroLocalidade` |
| 31 | Portar `proximidade`, `municipios.json`, `useMunicipios` | Teste do Busca-rodas (`proximidade.test.mjs`) passa em Vitest; origem dos dados registrada |
| 32 | Lista de ofertas com preço de venda e aluguel, total mensal e cor de distância | Colunas por finalidade; centavos corretos; sem filtro por título como fonte de dado |
| 33 | PWA: manifesto, service worker `injectManifest`, instalação | Instalável no Chrome; push e `notificationclick` funcionam; `tag` por monitoramento; URL do SW sem `localhost` |
| 34 | `NotificationChannel` e `WebPushChannel` | Inscrições em tabela; 404 e 410 removem; chave VAPID por API; envio fora do loop bloqueante |
| 35 | Notificação de novidade e de queda de preço (I7) com texto por vertical | Texto vem de `x-platform`; deep-link abre o monitoramento; teste com canal falso |
| 36 | `docker-compose` e imagens | `docker compose up` em loopback; volume nomeado; um único worker; reinício mantém dados |
| 37 | Documentar o procedimento de atualização da fonte quebrada | `docs/fontes/olx-imoveis.md` com passos: capturar fixture, ajustar YAML, regravar golden, registrar `last_verified` |
| 38 | Verificação ao vivo manual (`-m live`) | Roda só local; registra data, perfil e versão; falha com mensagem útil se o formato mudar |

---

## 6. Riscos de portabilidade e mitigações

### 6.1 Acoplamentos a veículos que não podem vir junto

| Onde [V] | Acoplamento | Mitigação |
| --- | --- | --- |
| `db.py`: `monitoramento_parametro(marca, modelo NOT NULL, ano_min, ano_max, preco_min, preco_max, localizacao)` e `_semear_monitoramento_padrao` | Parâmetros de veículo como colunas | `parametros_json` validado pelo schema da vertical; sem seed |
| `offer_store._inserir_parametro` | Levanta erro sem `modelo` | Validação delegada ao schema da vertical |
| `api._validar_parametros_avulso` | Exige `modelo`, valida `ano_*` e `preco_*` | Validação pelos modelos Pydantic gerados do schema |
| `oferta.data_leilao`, `_row_to_anuncio`, `_row_to_novidade` | Conceito de leilão como coluna | Atributos da vertical em JSON e colunas próprias de preço (D19) |
| `scheduler._listar_fontes` | Todas as fontes para todo monitoramento | Fontes por vertical (I10) |
| `notification_service` | Ícone `car-icon.svg`, `mailto:admin@buscador-veiculos.com`, emoji de carro, "veículo" no texto | Configuração e textos por vertical |
| `localizacao.py` (`locais_olx`) | Parser do payload da OLX dentro do módulo de geografia, usado pelo motor (`adaptive_scraper` importa `enriquecer_localizacao`) | Extrator genérico no engine; geografia como plugin opcional (M11) |
| `adaptive_scraper._search_model` | Usa `params['modelo']` e injeta `info['modelo']` | Reescrito |
| Front: `VehicleCard`, `ParametrosEditor`, `OffersTable`, `index.html`, `App.jsx` | Textos, colunas e emoji de veículo | `ListingCard`, `SchemaForm`; textos da vertical |
| Glossário `CONTEXT.md` | "Veículo", "Leilão", "carroceria" | Reescrita (1.4) |

Defesa permanente: teste que procura no `engine/` e na `platform/` palavras como `veiculo`, `marca`, `modelo`, `km`, `leilao`, `imovel`, `aluguel` e falha se aparecerem (exceto em fixtures e documentação). Heurística grosseira, mas barata.

### 6.2 APScheduler e lock por fonte

- **APScheduler.** A versão estável é a 3.11.3 (`requires-python >=3.8`); no PyPI só há alfas da 4.x (4.0.0a1 a a6) [V]. Fixar `<4`. O padrão do Busca-rodas é aproveitável: jobs em memória reconstruídos da tabela `monitoramento` no start (`restaurar`), `coalesce=True`, `max_instances=1`, `misfire_grace_time=3600`, estado re-checado no disparo [V]. Riscos: (a) **vários processos** (`uvicorn --workers N` ou `--reload`) criam jobs duplicados; (b) `CronTrigger` alinhado ao relógio de parede faz o restore recomeçar no mesmo horário (comportamento desejado, mantido). Mitigação: um worker, `IMOVEIS_SCHEDULER_ENABLED`, e, se quiser tirar o scheduler da API, um processo `worker` separado. Alternativa descartada por ora: laço `asyncio` próprio (~100 linhas) para se livrar da dependência; só vale se a 3.x ficar sem manutenção [NV].
- **Lock por fonte.** `FonteLocks` é um dicionário de `asyncio.Lock` em um singleton **do processo** [V]. O comentário em `main.py` diz que ele vale "sistema todo", mas um `python main.py` em outro processo **não compartilha** o lock com a API. Para o novo projeto, que prevê CLI da plataforma e possivelmente worker separado, o limite precisa ser **persistido**: tabela `fonte_estado(fonte, proxima_permitida_em, falhas_seguidas, pausada_ate)`, lida e atualizada com `BEGIN IMMEDIATE`. Isso também sustenta D16 (atraso mínimo, aumento após 429/403, disjuntor). O engine, standalone, usa a versão em memória. Detalhe no estudo S2.
- **Atraso entre requisições.** Hoje `random.uniform(2, 5)` fixo, **antes** de cada busca [V]; vira política configurável por fonte.

### 6.3 PR #10 aberta (schema v5)

Estado em 2026-12-04 [V: `gh pr view`]: `feat/dedup-oferta`, **aberta**, 19 arquivos, +2.500 e −203 linhas, `mergeable: CONFLICTING` (`mergeStateStatus: DIRTY`), última atualização 2026-12-04T01:28Z. Conteúdo: schema v5 com `anuncio_monitoramento` (presença por Monitoramento, com primeira/última vez e último preço visto), `oferta_estado` (estado global do anúncio com uma linha por período sem mudança, índice único parcial para um só estado corrente), `oferta` reduzida à entrada do anúncio no Monitoramento, migração com backup `*-pre-v5.db`, normalização do estado (45000 = "45000.0"), deduplicação do link na verificação, push de queda de preço (B-029), `BEGIN IMMEDIATE` na gravação. Os autores citam 310 testes passando em Python 3.11 e seis arquivos de teste novos (`test_migracao_v5`, `test_estado_oferta`, `test_dedup_gravacao`, `test_dedup_cascata`, `test_queda_preco`, `test_regressao_revisao`).

Implicações:

1. **Não portar `db.py` e `offer_store.py` de nenhum dos dois estados.** A v4 de `origin/main` será substituída; a v5 ainda não foi mergeada e conflita.
2. A PR #10 é **insumo do S3** (histórico de preço por período, presença por monitoramento, queda de preço), que são os requisitos I7 e I8 do PRD. Ler `docs/DESENHO_DEDUP_OFERTA.md` (existe nessa branch, **não lido neste estudo** [NV]) antes de fechar o modelo.
3. Os testes novos da PR são boa especificação, mas amarrados à estrutura de tabelas dela; reaproveitar os **casos**, não o código.
4. **Ponto de congelamento:** registrar no `docs/` o SHA do Busca-rodas usado como referência (`080bdb1` para `main`; o SHA da cabeça da PR #10 se for usada). Se a PR for mergeada ou alterada antes do slice 6, reler o diff.
5. Nada a fazer no Busca-rodas por causa deste projeto (D1).

### 6.4 Outros riscos

| # | Risco | Mitigação |
| --- | --- | --- |
| 1 | Colisão `platform` com a stdlib | Pacote `scraper_platform` (2.1) |
| 2 | Python 3.9 no Dockerfile antigo e dependências hoje `>=3.10` [V] | `requires-python >=3.11`; imagem Python 3.12 |
| 3 | `requirements.txt` sem versões [V] | `uv.lock` + `--locked` no CI; `curl_cffi` fixado |
| 4 | Singletons criados na importação (`api.py`) que obrigam truques nos testes | `create_app(settings)`; injeção de dependências |
| 5 | Chave pública VAPID no código do front [V] e `subscriptions.json` em arquivo | Chave pela API; inscrições em tabela; `.env` fora do Git |
| 6 | `municipios.json` sem origem registrada para lat/lon | Documentar fonte e licença; se não der, regenerar a partir de fonte aberta conhecida (IBGE para nomes) [NV: IBGE não publica coordenadas dos centroides na mesma tabela; a fonte das coordenadas precisa ser identificada] |
| 7 | Fixtures com dados de terceiros e peso | Decisão em 2.4 |
| 8 | Duplicação de regiões e UFs entre back e front [V] | Teste de igualdade ou fonte única servida pela API |
| 9 | SQLite em WAL sobre bind mount no Windows/Docker | Volume nomeado [NV: comportamento exato não testado] |
| 10 | Saltos de versão do front (React 19, Vite 8, Mantine 9) | Issue de upgrade separada; portar primeiro o que funciona |
| 11 | Textos e emojis em `print` e no código do push | Textos em modelos da vertical; logging estruturado |
| 12 | Escopo do motor genérico atrasar o produto (risco do PRD) | Cada abstração só entra se imóveis ou a vertical de brinquedo a exigir |
| 13 | A decisão de PWA vs nativo muda o canal de push | `NotificationChannel` e coluna `kind` desde o início |
| 14 | Servidor exposto por engano com token fraco | Porta em loopback por padrão; `gen-token` gera 32 bytes aleatórios; documentação do D11 |

---

## 7. Perguntas para o usuário (consolidado)

1. **Licença:** Apache-2.0 (recomendada), MIT ou outra?
2. **Fixtures da OLX:** payload reduzido no repositório, Git LFS, ou só locais?
3. **PWA apenas ou também nativo?** (recomendação: PWA, com canal de notificação abstrato)
4. **Geografia (`geo_br`)** dentro do engine como plugin, ou pacote separado?
5. **npm ou pnpm?** Versões do front: subir já para React 19/Vite 8/Mantine 9 ou portar primeiro com as atuais?
6. **Token:** `localStorage` com `Authorization: Bearer` (recomendado para uso pessoal) ou cookie `HttpOnly`?
7. **`municipios.json`:** você sabe a origem dos dados de latitude e longitude?
8. **Nomes de pacote** (`scraper_engine`, `scraper_platform`, `scraper_imoveis`): ok?

---

## 8. Fontes

Acessos em 2026-12-04, salvo indicação.

Código local (somente leitura), Busca-rodas `origin/main@080bdb1`: `Scraper/{api,scheduler,offer_store,db,notification_service,difference_detector,localizacao,main,generate_vapid_keys}.py`, `Scraper/engines/*`, `Scraper/config/*`, `Scraper/tests/*` (contagem por `grep`), `Scraper/{requirements.txt,Dockerfile.scraper,.gitignore}`, `docker-compose.yml`, `LICENSE`, `docs/CONTEXT.md`, `web-interface/{package.json,vite.config.js,index.html,Dockerfile.web}`, `web-interface/public/sw.js`, `web-interface/src/**`. Planejamento: `00-decisoes.md`, `prd.md`, `analise-e-planejamento-inicial.md`, `poc1/` a `poc3/` desta pasta.

GitHub: PR #10 do Busca-rodas, via `gh pr view 10 --repo Gjomesquita/Busca-rodas` (título, estado, arquivos, `mergeable`).

Web:

- uv, workspaces: https://docs.astral.sh/uv/concepts/projects/workspaces/
- uv, integração com GitHub Actions: https://docs.astral.sh/uv/guides/integration/github/
- MDN, Secure Contexts: https://developer.mozilla.org/en-US/docs/Web/Security/Secure_Contexts
- MDN, Push API: https://developer.mozilla.org/en-US/docs/Web/API/Push_API
- WebKit, Web Push no iOS e iPadOS: https://webkit.org/blog/13878/web-push-for-web-apps-on-ios-and-ipados/
- vite-plugin-pwa, `injectManifest`: https://vite-pwa-org.netlify.app/guide/inject-manifest
- Python, versões e fim de vida: https://devguide.python.org/versions/
- Mozilla, FAQ da MPL 2.0: https://www.mozilla.org/en-US/MPL/2.0/FAQ/
- Apache Software Foundation, compatibilidade com a GPL: https://www.apache.org/licenses/GPL-compatibility.html
- Licenças e versões, PyPI (JSON `https://pypi.org/pypi/<pacote>/json`): curl_cffi, fastapi, pydantic, pydantic-settings, uvicorn, apscheduler, pywebpush, py-vapid, cryptography, aiohttp, beautifulsoup4, selectolax, lxml, pyyaml, ruamel.yaml, typer, httpx, jsonpath-ng, pytest, pytest-asyncio, ruff, mypy, uv
- Licenças e versões, npm (`https://registry.npmjs.org/<pacote>/latest`): react, react-dom, vite, `@mantine/core`, `@mantine/hooks`, `@mantine/form`, `@vitejs/plugin-react`, vite-plugin-pwa, workbox-window, workbox-precaching, typescript, vitest, `@tanstack/react-query`, zod, ajv, `@rjsf/core`, `@rjsf/mantine`
- Não consegui abrir (timeout): texto da AGPL-3.0 em https://www.gnu.org/licenses/agpl-3.0.html. As afirmações sobre a Seção 13 e a compatibilidade da AGPL ficaram [NV].

Script auxiliar usado: `(pasta temporária, não versionada)/lic.py` (consulta licenças no PyPI e no npm).
