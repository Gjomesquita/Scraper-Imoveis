# PRD — Motor de scraping agnóstico e produto de busca de imóveis

> Cópia em Markdown do doc do Claude Docs, salva em 2026-12-04 (revisão 32).
> Rascunho atualizado com as decisões de 2026-12-04. Referência de decisões e evidências: `00-decisoes.md`. Se houver divergência, `00-decisoes.md` vale.

> **Nota (2026-12-07):** decisões D42 em diante estão em `docs/decisoes/` e ainda não entraram nesta cópia. Em particular: M8 (nomes da saída) segue D48 e D52; M12 (CLI) segue D53, D54, D61, D62 e D72; estatísticas seguem D63 e D69. Banco e execução da plataforma: D97 a D105; agendamento: D106 a D110; API: D111 a D113; front: D114 e D115. O tipo `comercial` (I2) está fora (D79, D92).

## Visão e objetivos

O produto é um motor de scraping declarativo e independente de domínio, mais um primeiro produto construído sobre ele: busca e monitoramento de imóveis para aluguel e compra.

**Problema.** Quem procura imóvel precisa consultar vários portais um a um, repetir filtros e comparar à mão; os bons anúncios somem rápido. Do lado técnico, o motor do Busca-rodas serve só para veículos: o que muda entre assuntos está misturado ao código.

**Objetivos**

1. Motor onde incluir uma fonte ou um assunto novo seja escrever dados (spec e schema), não código.
2. Motor utilizável sozinho, por CLI e como biblioteca, sem banco nem servidor web.
3. Produto de imóveis com monitoramentos, histórico de preço e alerta de novidades.
4. Falhas visíveis: bloqueio, mudança de layout e página vazia aparecem como erro, não como "zero resultados".

**Repositório.** Projeto novo, separado do Busca-rodas, que segue evoluindo por conta própria.

## Personas e casos de uso

Hipótese inicial de três perfis, a confirmar na validação.

| Persona | Necessidade | Caso de uso principal |
| --- | --- | --- |
| Quem compra | Achar imóvel em faixa de preço, região e tamanho, sem perder oportunidade | Monitoramento com alerta quando entra anúncio novo ou o preço cai |
| Quem aluga | Comparar valor total (aluguel, condomínio, IPTU) entre portais | Busca com filtro por valor total mensal e bairro |
| Quem desenvolve | Raspar um assunto diferente (outro tema, outro país) | Escrever uma spec e um schema, rodar `scrape` e receber JSONL |

## Escopo do MVP

O MVP prova o motor de ponta a ponta com uma fonte de imóveis, aluguel e compra; a ampla cobertura de portais fica para depois.

**Dentro**

- Motor com spec declarativa, extratores CSS e JSON embutido, paginação, normalizadores, retry e rate limit.
- CLI standalone com saída JSONL.
- Vertical de imóveis com um portal (OLX Imóveis, decidido).
- Monitoramentos com frequência, histórico de ofertas, novidades e notificação.
- Interface web para criar monitoramentos e ver resultados.

**Fora (por enquanto)**

- Segundo e terceiro portais, e portais que exigem renderização JS ou resolver anti-bot.
- Dedupe do mesmo imóvel entre portais.
- Acesso pelo celular via internet (adiado; o MVP é web local, com PWA).
- App nativo, contas de usuário e multi-tenant.
- Mapa, galeria de fotos e avaliação de preço.

## Requisitos do motor

Cada requisito abaixo deve poder ser verificado por teste automatizado.

| ID | Requisito |
| --- | --- |
| M1 | Uma fonte é descrita por spec em YAML, validada por Pydantic: fetch, request, extract, fields, paginate; comentários e campos `notes` e `last_verified` ajudam a manutenção |
| M2 | O builder de URL mapeia parâmetros da vertical para path e query, com transformações e omissão de nulos; parâmetro sem mapeamento gera aviso, não erro |
| M3 | Extratores: CSS, JSON embutido, payload RSC do Next.js (validado nas PoCs com a OLX) e API JSON |
| M4 | Campos com `path`, cadeia de normalizadores nomeados e tipos (texto, dinheiro, inteiro, decimal, data, enum, lista, url) |
| M5 | Atributos mapeados por regras na spec da vertical (nome da fonte para campo da vertical), sem termos fixos no código |
| M6 | Paginação por parâmetro de página, offset, cursor ou link seguinte, com `max_pages` e condições de parada |
| M7 | Fetch assíncrono sem bloquear o loop, com timeout, retry com backoff e `curl_cffi` com impersonation de navegador |
| M8 | Saída genérica em JSONL: `link`, `titulo`, `fonte` obrigatórios; `preco`, `imagem`, `localizacao`, `atributos`, `extras` opcionais |
| M9 | Cada execução devolve estatísticas (páginas, itens brutos, descartados por motivo, status HTTP) e erros; bloqueio ou layout quebrado nunca vira lista vazia silenciosa; a contagem de itens é conferida contra o total que a página declara (na OLX, `totalOfAds`) |
| M10 | Preço mantém os centavos; item sem preço segue com `preco` nulo; item sem campo obrigatório (por exemplo slot de publicidade) é descartado e contado |
| M11 | Plugins opcionais pós-extração (por exemplo geografia do Brasil); o núcleo não depende deles |
| M12 | CLI: `scrape --spec --params`, JSONL em stdout, logs em stderr, código de saída 0, 1 ou 2 |
| M13 | O núcleo não depende de servidor web, banco nem agendador |
| M14 | Cada fonte declara `robots_policy` (`strict` ou `ignore`); padrão `strict`; a escolha é registrada no log a cada execução |
| M15 | Espaçamento dinâmico entre requisições por domínio: atraso mínimo com variação aleatória, aumento após 429, 403 ou resposta lenta, respeito a `Retry-After` e disjuntor por fonte que pausa após falhas seguidas (desenho no estudo S2; valores iniciais confirmados em D35, ajustáveis na spec) |

## Requisitos do produto de imóveis

O produto reaproveita o modelo do Busca-rodas (Anúncio, Oferta, Verificação, Novidade, Monitoramento) com parâmetros e atributos próprios de imóveis.

| ID | Requisito |
| --- | --- |
| I1 | Finalidade (aluguel ou compra) é parâmetro obrigatório de toda busca e campo de cada anúncio, derivada do campo estruturado da fonte; na OLX, `listingCategoryId` (1001 venda, 1002 aluguel), decidido em D32 |
| I2 | Parâmetros: tipo (apartamento, casa, terreno, comercial), cidade e bairro, preço mínimo e máximo, quartos, área mínima, vagas; cidade e bairro são filtrados depois da extração enquanto a fonte não oferecer filtro próprio |
| I3 | Atributos extraídos: área (m²), quartos, banheiros, vagas, condomínio, IPTU, tipo do imóvel |
| I4 | Modelo de preço: `preco_venda` e `preco_aluguel` , preenchidos conforme a finalidade (I1); condomínio e IPTU separados; valor total mensal calculado só para aluguel; condomínio R$ 0 é diferente de ausente |
| I5 | Dados vêm só dos campos estruturados da fonte; o título do anúncio nunca é fonte de preço ou atributos |
| I6 | Monitoramento com frequência, estados (ativo, pausado, arquivado), notificação ligada ou desligada e lista própria |
| I7 | Novidade: anúncio visto pela primeira vez no Monitoramento; mudança de preço também gera aviso |
| I8 | Histórico de preço por anúncio, com identidade pelo `listId` da fonte |
| I9 | Favoritos e exclusões por Monitoramento, com reaparecimento desfazendo a exclusão |
| I10 | Cada Monitoramento só consulta as fontes da vertical dele |
| I11 | Filtro por região, estado e distância até uma cidade de referência |
| I12 | Notificação push com texto da vertical |
| I13 | Anúncio que oferece venda e aluguel no mesmo item são dois anúncios separados (dois `listId`, um preço cada); não existe finalidade `ambas` (D32) |

## Requisitos não funcionais

- **Robustez:** uma fonte ou um item que falha não derruba os demais; toda falha tem motivo registrado.
- **Observabilidade:** logging estruturado da biblioteca padrão com saída JSON; contadores por execução; HTML de debug apenas sob flag.
- **Testabilidade:** fixtures de HTML real por fonte (já coletadas nas PoCs), golden files e `FakeFetcher`; testes herméticos, sem rede; testes ao vivo fora do CI.
- **Desempenho:** o fetch não bloqueia o event loop; espaçamento por domínio configurável.
- **Manutenção:** consertar uma fonte quebrada é editar a spec, sem tocar no núcleo; versão do `curl_cffi` fixada.
- **Ferramentas:** `uv`, `pytest`, `ruff`, `mypy` (estrito no motor), Pydantic v2, migrações em SQL numerado com tabela `schema_version`, GitHub Actions; npm no front (D28).
- **Segurança local:** servidor com host e porta configuráveis e API protegida por token (guardado no localStorage do navegador e enviado como Bearer, D29), para que o acesso remoto futuro não exija reescrita.
- **Legal e ético:** uso pessoal, requisições saindo da máquina do usuário e taxa baixa. O `robots.txt` da OLX bloqueia os parâmetros de busca que o produto usa (`ps`, `pe`, `rs`, `re`, `o=`); o usuário decidiu seguir com política pragmática e assume o risco. Os Termos de Uso da OLX não foram verificados.

## Métricas e marcos

Metas propostas, sem base histórica; ajustar na validação.

| Marco | Critério de pronto |
| --- | --- |
| Motor com uma fonte | Spec validada; golden files passando; saída JSONL com preço em centavos; erros explícitos |
| Imóveis com uma fonte | Aluguel e compra com área, quartos e vagas extraídos em pelo menos 90% dos cards da fixture |
| Monitoramento ponta a ponta | Novidade e queda de preço geram notificação |
| Prova de agnosticismo | Uma vertical de outro assunto adicionada apenas com spec e schema, sem alteração no núcleo |

**Métricas contínuas:** taxa de execuções com erro detectado, cards descartados por motivo, tempo por fonte.

## Riscos e premissas

| Risco | Efeito | Mitigação |
| --- | --- | --- |
| Anti-bot e Cloudflare | Fonte inviabiliza o MVP | Nas PoCs, `curl_cffi` passou em 9 de 9 requisições à OLX a partir do computador do usuário; o `impit` (Node) deu 403 na mesma máquina. Amostra pequena: repetir no equipamento do servidor e vigiar ao longo do tempo |
| Bloqueio de IP ao paginar | Fonte para de responder | Espaçamento dinâmico, `max_pages` baixo, backoff e pausa após falhas |
| Mudança de layout ou do payload | Extração quebra em silêncio | Estatísticas por execução, alerta quando os itens caem a zero, smoke test ao vivo |
| `robots.txt` e Termos de Uso da OLX | Bloqueio ou risco jurídico | Decisão consciente do usuário (política pragmática, `robots_policy` por fonte); Termos ainda não verificados |
| Dados inconsistentes no anúncio | Preço ou atributos errados | Só campos estruturados; o título é texto livre e não é usado |
| Cobertura menor que a prometida | Terrenos e imóveis comerciais ainda não validados; filtro por cidade e bairro pendente | Estudo das páginas salvas antes de novas requisições |
| Duplicatas entre portais | Mesmo imóvel notificado várias vezes | Fora do MVP; chave de similaridade depois |
| Escopo do motor genérico | Atraso no primeiro produto | Genérico só onde o segundo caso real pede; imóveis valida cada abstração |

**Premissas:** stack Python (FastAPI) e React; SQLite; uso pessoal e local, com o servidor no PC de casa ou em um mini-servidor e o celular como cliente; reaproveitar o modelo de domínio e a lógica de novidade do Busca-rodas.

## Decisões tomadas

As questões abertas do rascunho anterior foram respondidas em 2026-12-03 e 2026-12-04; o histórico completo, com a evidência das PoCs, está em `00-decisoes.md`.

| Tema | Decisão |
| --- | --- |
| Repositório | Novo, separado do Busca-rodas: `Scraper-Imoveis` (D1, D21) |
| Uso | Pessoal e open source, sem contas de usuário (D4) |
| Licença | Apache-2.0 (D25) |
| Stack | A mesma do Busca-rodas: Python (FastAPI) e React com Vite e Mantine (D7) |
| Onde roda | Todas as buscas, avulsas e monitoradas, no servidor, que fica no PC de casa ou em um mini-servidor; o celular é só cliente (D8 a D10) |
| Interface | PWA; a escolha entre PWA apenas e app nativo segue em aberto (D22) |
| Acesso remoto | Adiado; foco na web local (D11) |
| Geografia | Só Brasil no MVP; a geografia do Brasil é um plugin dentro do motor, em diretório separado (D23, D27) |
| Banco | SQLite, com migrações em SQL numerado (D12, D15) |
| Estrutura | Monorepo com `engine/`, `platform/`, `verticals/`, `web/` (D13); pacotes `scraper_engine`, `scraper_platform`, `scraper_imoveis` (D31) |
| Spec das fontes | YAML validado por Pydantic v2; saída em JSONL (D14) |
| Ferramentas | `uv`, `pytest`, `ruff`, `mypy`, GitHub Actions, `docker-compose` (D15); `npm` no front (D28) |
| Primeira fonte | OLX Imóveis (D5) |
| `robots.txt` | Política pragmática para a OLX, com `robots_policy` configurável por fonte; "caso a caso" vale só para o `robots.txt` (D6, D17, D24) |
| Espaçamento de requisições | Dinâmico; desenho do estudo S2 confirmado, valores iniciais ajustáveis na spec (D16, D35) |
| Modelagem de imóveis | Confirmada em 2026-12-04: só campos estruturados (D18); `preco_venda` e `preco_aluguel` (D19); total mensal só para aluguel; filtro de cidade e bairro após a extração (D20, provisório) |
| Token da API | `localStorage`, enviado como `Authorization: Bearer` (D29) |
| Fixtures de teste | Payload reduzido e anonimizado no repositório: lista de permissão de campos, limpeza de texto livre, ids e fotos trocados, teste de contrato no CI (D26, D41) |
| Finalidade | Pelo campo `listingCategoryId` da OLX (1001 venda, 1002 aluguel); venda e aluguel no mesmo item são dois anúncios, sem o valor `ambas` (D32) |
| Versões do front | Portar primeiro com as versões atuais de React, Vite e Mantine; subir depois (D33) |
| Segunda vertical | Só depois do MVP (D34) |
| Modelo de dados | Estudo S3 confirmado: dinheiro em centavos, baseline por monitoramento, `oferta` só por mudança de estado, sumiço após 3 verificações, datas em UTC (D36); DDL tipado com catálogo de vertical, domínio e fonte, FKs, enums e datas conferidas pelo banco (D37, D38) |
| Coordenadas dos municípios | `municipios.json` reaproveitado como está; origem e licença não verificadas (D30) |

## Questões em aberto

O PRD só fica aprovado depois destas respostas; o que já foi decidido está na seção anterior.

- [ ] **Interface:** PWA está decidido (D22); app nativo só entra se surgir uma necessidade concreta. A escolha final fica em aberto por decisão do usuário.
- [ ] **Terrenos e imóveis comerciais:** as rotas da OLX foram achadas (`/imoveis/terrenos` e `/imoveis/comercio-e-industria`); o formato do payload delas ainda não foi verificado e exige requisição.
- [ ] **Cidade e bairro:** a OLX não tem filtro próprio (só estado); o filtro depois da extração (D20) segue provisório.
- [ ] **Rodada de requisições à OLX**, com autorização: as 7 requisições do estudo S1 e a medição de latência do estudo S2.
