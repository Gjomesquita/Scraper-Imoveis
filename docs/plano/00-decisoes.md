# Registro de decisões — Motor de scraping agnóstico + busca de imóveis

> **Notas (2026-12-07):** a D16 ("desenho a detalhar") foi fechada pela D35; a pendência de saúde da fonte citada na D36 foi resolvida pela D37.

> **Nota (2026-12-13, D121):** a D20 (filtro de cidade depois da extração, provisória) foi encerrada: a busca na OLX passa a ser por cidade na URL, com o filtro como garantia; `max_pages` da OLX passa a 2.

> **Nota (2026-12-12, D120):** na spec da OLX, os valores iniciais da D35 mudam: `min_delay_s` 12, `max_requests_per_run` 18, `max_run_s` 420.

> **Nota (2026-12-12):** "celular pode fazer busca avulsa localmente" (entendimentos) foi superado pela D9: a busca avulsa roda no servidor (D111 item 4).

> **Nota (2026-12-13, D122):** a autenticação por token da D11 e da D29 vira o padrão, não mais a única opção: com `IMOVEIS_AUTH=desligada` a API local dispensa o token.

> **Continuação:** decisões a partir da D42 ficam em `docs/decisoes/` (um arquivo por decisão, índice no `README.md` daquela pasta).

Arquivo vivo: cada decisão entra com data e status. Última atualização: 2026-12-04.

> **Registro vivo no repositório (desde a fatia S0, 2026-12-07).** Esta pasta (`docs/plano/`) é a continuação da pasta de planejamento original e passa a ser mantida aqui. As menções a "Claude Docs" e a "fixtures nesta pasta" valem para o planejamento original: o HTML bruto das fixtures e as saídas das PoCs **não são versionados** (D41, `.gitignore`). Os scripts das PoCs e o DDL tipado (`ddl-v2/`) são referência para as fatias S2 e S6, não código do produto.

## Documentos relacionados

- Análise e planejamento inicial (Claude Docs) (documento privado, fora do repositório)
- PRD (Claude Docs, atualizado em 2026-12-03 com as decisões D1 a D20; ainda em validação) (documento privado, fora do repositório)
- Estudo de scraping em TypeScript: `01-estudo-scraping-typescript.md` (concluído em 2026-12-03, cerca de 33 fontes citadas)
- Cópias em Markdown dos dois docs do Claude Docs, nesta pasta: `prd.md` (revisão 26) e `analise-e-planejamento-inicial.md` (revisão 8). São instantâneos de 2026-12-04; se os docs mudarem no Claude Docs, a cópia precisa ser regerada
- PoCs com scripts e fixtures nesta pasta: `poc1/` (fetch com `curl_cffi`), `poc2/` (spec YAML e extrator), `poc3/` (compra e outros tipos)
- O doc de análise e planejamento inicial (Claude Docs) registra o estado anterior às decisões D7 a D20 e ganhou, em 2026-12-04, uma seção final "Atualização" que resume D7 a D31 e os estudos S1 a S4. Esta página continua sendo a referência atual
- Origem: repositório Busca-rodas (veículos); PR #12 mergeada com a correção dos bugs de preço: https://github.com/Gjomesquita/Busca-rodas/pull/12
- Repositório novo: https://github.com/Gjomesquita/Scraper-Imoveis.git (nome decidido em D21)

## Decisões

| # | Decisão | Data | Status | Observação |
| --- | --- | --- | --- | --- |
| D1 | Criar o produto em um **repositório novo**, separado do Busca-rodas | 2026-12-03 | Decidido | O Busca-rodas evolui por conta própria; nada é refatorado lá por causa deste projeto |
| D2 | O motor de scraping será **agnóstico de domínio** e usável **standalone** (CLI com saída JSONL, sem servidor nem banco) | 2026-12-03 | Decidido | Fallbacks fixos (km, cor, motor...) saem do código e vão para a vertical declarativa |
| D3 | Primeiro produto: **busca e monitoramento de imóveis** (aluguel e compra) | 2026-12-03 | Decidido | |
| D4 | **Uso pessoal / open source** | 2026-12-03 | Decidido | Sem contas de usuário nem multi-tenant no MVP |
| D5 | **Primeira fonte: OLX Imóveis** | 2026-12-03 | Decidido | Reaproveita parser de localização e o conhecimento do payload Next.js |
| D6 | **Política de termos de uso e robots.txt: decidir caso a caso** | 2026-12-03 | Decidido | Risco de bloqueio e jurídico assumido pelo usuário; registrar a decisão de cada fonte |
| D7 | **Stack: a mesma do Busca-rodas** (Python/FastAPI no backend, React + Vite + Mantine no front) | 2026-12-03 | Decidido | Substitui a avaliação anterior (Python vs TypeScript). O estudo de TypeScript fica como referência; a recomendação dele por TS dependia de rodar o motor no celular, o que D9 tornou desnecessário. O `curl_cffi` passou pela Cloudflare da OLX na PoC-1 (2026-12-03), em amostra pequena |
| D8 | Cliente web deve funcionar no **celular** | 2026-12-03 | Decidido (forma em aberto) | Cliente do servidor; ver D9 e D11. Ainda não respondido: PWA apenas, ou também app nativo |
| D9 | **Todas as buscas (avulsas e monitoradas) rodam no servidor**; o celular é só cliente | 2026-12-03 | Decidido | O motor não precisa rodar no celular; dispensa Capacitor/WebView para scraping |
| D10 | O servidor roda **no PC de casa ou em um mini-servidor** | 2026-12-03 | Decidido | IP residencial; exige máquina sempre ligada para o monitoramento |
| D11 | Acesso pelo celular via internet: **adiado**; foco inicial na **web local** | 2026-12-03 | Decidido | Opções para depois: Tailscale (recomendada), Cloudflare Tunnel, porta aberta com HTTPS. Para não encarecer a decisão tardia: host e porta configuráveis, URL da API configurável no front (nada fixo em `localhost`), autenticação por token desde o início, CORS configurável |
| D12 | **Banco: SQLite** | 2026-12-03 | Decidido | Migração: abordagem em aberto (ver perguntas) |
| D13 | **Monorepo com separação por diretórios** | 2026-12-03 | Decidido | Diretórios propostos: `engine/`, `platform/`, `verticals/`, `web/`; gerenciador de workspaces: `uv` (D15) |
| D14 | **Spec das fontes em YAML**, validada por Pydantic v2; saída do motor em JSONL | 2026-12-03 | Decidido (confirmado pelo usuário) | Motivo: os comentários ajudam um agente (e o usuário) a ajustar seletores quebrados; o usuário não pretende editar à mão. Cuidado: reescrita programática precisa preservar comentários (ruamel.yaml); campos `notes` e `last_verified` por fonte são candidatos a complementar os comentários |
| D15 | **Ferramentas Python aprovadas:** `uv`, `pytest` (+ `pytest-asyncio`, `FakeFetcher`), `ruff`, `mypy` (estrito no motor), Pydantic v2, migrações com SQL numerado + tabela `schema_version`, `logging` da biblioteca padrão com saída JSON, GitHub Actions (ruff, mypy, pytest; testes ao vivo fora do CI), `docker-compose` | 2026-12-03 | Decidido | Recomendações aprovadas pelo usuário |
| D17 | **Política de robots.txt da OLX: pragmática** (usar `ps/pe/rs/re/o=` como o Busca-rodas), com **`robots_policy` configurável por fonte** na spec (`strict` ou `ignore`) | 2026-12-03 | Decidido | Uso apenas local, com requisições saindo da máquina pessoal. O robots.txt da OLX bloqueia esses parâmetros; a decisão é consciente, o risco de bloqueio e jurídico é do usuário, e os Termos de Uso da OLX seguem **não verificados**. Padrão do campo para fontes novas: `strict`; a OLX fica com `ignore`, registrado no log a cada execução |
| D16 | **Espaçamento dinâmico entre requisições** | 2026-12-03 | Proposto pelo usuário; desenho a detalhar | Não substitui a política do robots.txt (ver perguntas): espaçar as requisições não torna permitida uma URL que o robots.txt bloqueia |
| D18 | **Os dados do anúncio vêm só dos campos estruturados do payload; o título nunca é fonte de preço ou atributos** | 2026-12-03 | Decidido (confirmado pelo usuário em 2026-12-04) | Título é texto livre do anunciante: 32 de 50 não trazem valor e 4 de 18 divergem do total calculado (PoC-2) |
| D19 | **Modelo de preço da vertical de imóveis:** dois campos de valor, `preco_venda` e `preco_aluguel`; condomínio e IPTU separados; `total_mensal` calculado só a partir de `preco_aluguel`; condomínio `0` é diferente de ausente | 2026-12-03 | Decidido (confirmado pelo usuário em 2026-12-04, opção A) | Há anúncios com valor de compra e valor de aluguel, o que justifica os dois campos. Tratamento do anúncio que oferece venda e aluguel no mesmo item ainda em aberto |
| D20 | **Filtro de cidade e bairro aplicado depois da extração**, enquanto não se achar mecanismo da OLX | 2026-12-03 | Provisório | A OLX descarta "sao-paulo-e-regiao" e devolve o estado inteiro (PoC-3) |
| D21 | **Repositório novo: `Scraper-Imoveis`** (https://github.com/Gjomesquita/Scraper-Imoveis.git) | 2026-12-04 | Decidido | Licença ainda em aberto (estudo S4 compara as opções) |
| D22 | **Interface: PWA**, mantendo a escolha entre PWA apenas e app nativo **em aberto** | 2026-12-04 | Decidido (com ressalva) | O MVP é web com PWA; um app nativo só entra se uma necessidade concreta aparecer. Com D9 (busca no servidor) o app nativo não é necessário para scraping |
| D23 | **Só Brasil no MVP** | 2026-12-04 | Decidido | O motor continua agnóstico; geografia do Brasil fica em plugin (`geo_br`) |
| D24 | **"Decidir caso a caso" vale apenas para o `robots.txt`** (esclarece D6) | 2026-12-04 | Decidido | Frequência e taxa de requisição não são decididas caso a caso: seguem o espaçamento dinâmico (D16) e a configuração da fonte |
| D25 | **Licença: Apache-2.0** | 2026-12-04 | Decidido | Recomendada pelo estudo S4: dependências verificadas são permissivas; `pywebpush` é MPL-2.0 (por arquivo, compatível) |
| D26 | **Fixtures da OLX no repositório: payload reduzido e anonimizado** | 2026-12-04 | Decidido | As 9 páginas salvas somam 9,1 MB de conteúdo de terceiros; o repositório guarda só o necessário para os testes, sem dados pessoais. A regra de anonimização ainda precisa ser escrita |
| D27 | **Geografia do Brasil (`geo_br`) dentro do motor, em diretório separado** | 2026-12-04 | Decidido | Plugin opcional no pacote do motor; o núcleo não depende dele (M11) |
| D28 | **`npm` como gerenciador de pacotes do front** | 2026-12-04 | Decidido | As versões de React, Vite e Mantine seguem em aberto |
| D29 | **Token da API no `localStorage`**, enviado como `Authorization: Bearer` | 2026-12-04 | Decidido | Uso pessoal e local; cookie HttpOnly descartado |
| D30 | **`municipios.json` reaproveitado como está** | 2026-12-04 | Decidido | Ressalva: o S4 não achou o script gerador, então a origem e a licença das coordenadas não estão verificadas |
| D31 | **Nomes dos pacotes Python (os do S4):** `scraper_engine`, `scraper_platform`, `scraper_imoveis` (distribuições `scraper-engine`, `scraper-platform`, `scraper-imoveis`) | 2026-12-04 | Decidido | As pastas seguem como na D13 (`engine/`, `platform/`, `verticals/imoveis/`). O pacote não se chama `platform` porque colide com a biblioteca padrão |
| D32 | **Finalidade na OLX: `listingCategoryId`** (1001 venda, 1002 aluguel) | 2026-12-05 | Decidido | Substitui a regra por prefixo de `tipo_imovel` da PoC-2. "Venda e aluguel" no mesmo item são dois anúncios (S1), então o valor `ambas` do S3 sai. Vale para a OLX; outras fontes declaram a própria regra na spec. I13 do PRD e a confirmação C2 do S3 caem. Na PoC-2 (reexecutada sobre as 9 fixtures), 1 de 450 itens mudou: um aluguel sem `tipo_imovel` ganhou `preco_aluguel`. Categoria desconhecida deixa os dois preços nulos e conta no relatório |
| D33 | **Front: portar primeiro com as versões atuais** de React, Vite e Mantine | 2026-12-05 | Decidido | A subida para React 19, Vite 8 e Mantine 9 fica para depois do front funcionando |
| D34 | **Segunda vertical só depois do MVP** | 2026-12-05 | Decidido | A prova de agnosticismo (marco do PRD) acontece depois que imóveis estiver de pé |
| D35 | **Espaçamento, falhas e disjuntor: desenho do S2 confirmado** (S2-2 a S2-10): 8 tipos de falha, 403 e página de bloqueio nunca retentados, atraso 7 s + jitter 0 a 4 s, disjuntor por fonte (403: 2, 429: 3, rede: 5; pausa de 30 min dobrando até 6 h), `totalOfAds` separa zero legítimo de falha, saída 0/1/2, `strict` busca o robots.txt e `ignore` não, push só na abertura do disjuntor | 2026-12-05 | Decidido | Valores iniciais; ajustáveis na spec (`fetch.rate_limit`, `fetch.breaker`). Falha ou execução parcial nunca marca anúncio como sumido. A medição de latência segue dependendo da rodada autorizada de requisições |
| D36 | **Modelo de dados do S3 confirmado** (C1 a C14, com C2 substituída pela D32): centavos em `INTEGER`, baseline por monitoramento, alerta de queda só em `preco_venda`/`preco_aluguel` com tolerância R$ 1,00, exclusão com `motivo`, sumiço após 3 verificações `ok`, `oferta` só por mudança de estado, datas em UTC, filtro de cidade/bairro antes de persistir, retenção 365/90 dias, SQLite 3.37+, um JSON de parâmetros por monitoramento, spec extrai `oldPrice` e as flags | 2026-12-05 | Decidido | A tabela de saúde da fonte (S2 `source_health`, `domain_pacing`, `request_log`; S4 `fonte_estado`) ainda precisa ser unificada no DDL |
| D37 | **DDL tipado:** catálogo `vertical`, `dominio` e `fonte` (com `url_base`, `spec_arquivo`, `spec_hash`; o schema da vertical em `schema_versao` e `schema_hash`); saúde em `fonte_saude` e `requisicao_log`; `tipo_imovel` como enum com chave estrangeira (mapa na spec da fonte); datas conferidas pelo banco; frequência em minutos | 2026-12-05 | Decidido | Aprovado em 2026-12-07, com os ajustes da D38. Detalhes em `06-ddl-tipado-d37.md` e `ddl-v2/`. 99/99 verificações do S3 adaptadas e 32/32 novas. Substitui a proposta só de saúde da fonte e fecha a divergência S2/S3/S4 |
| D38 | **Tipos de data e hora e correções do DDL tipado:** `TIME`, `DATETIME` e `DATE` não existem em tabela `STRICT`; datas seguem `TEXT` ISO UTC com `Z` e `CHECK` (C9); hora do dia vira `hora_diario_min INTEGER` (0 a 1439); gatilhos garantem que o monitoramento só use fontes da própria vertical (I10); `url_base`, hashes (hexadecimal minúsculo), `host`, `spec_arquivo` (relativo) e contadores de `verificacao` com `CHECK` mais estrito | 2026-12-07 | Decidido | `verificar.py` 99/99 e `verificar_tipagem.py` 51/51 (19 testes novos). Regra fora do banco: com mais de uma fonte por monitoramento, a verificação só é `ok` se todas terminaram bem (S2-6). Detalhes em `06-ddl-tipado-d37.md`, seção "Ajustes da D38" |
| D39 | **Texto original do tipo do imóvel guardado em `oferta.atributos_json`** (chave `tipo_imovel_bruto`), sem coluna própria | 2026-12-07 | Decidido | Vale para qualquer atributo da spec sem coluna na `oferta`. Fica fora da chave de estado, então mudar só o texto não gera oferta nova. Item sem tipo na fonte não ganha a chave. `verificar.py` 101/101 |
| D40 | **`oferta.anunciado_em` mantém o nome**, genérico sobre o anúncio | 2026-12-07 | Decidido | Guarda a data que a fonte informa para o anúncio; na OLX é a da última renovação, não a da publicação. O significado por fonte fica documentado, sem renomear a coluna |
| D41 | **Regra de anonimização das fixtures:** lista de permissão de campos, limpeza de texto livre, troca consistente de ids com a tabela fora do repositório, fotos como marcador, página completa por assunto mais fixtures de caso, HTML mínimo com `self.__next_f.push`, ferramenta e teste de contrato no CI, aviso de conteúdo de terceiros | 2026-12-07 | Decidido | Aprovada em 2026-12-07. Detalhes em `08-proposta-anonimizacao-fixtures.md`. Evidência: 89 nomes de vendedor em `olxPay` (10 itens com `professionalAd = false`), 0 telefones, e-mails ou documentos nos 450 títulos |

## Entendimentos já estabelecidos

- Monitoramento com alerta confiável precisa de **servidor**; o celular sozinho não garante execução agendada (Android ~15 min mínimo e sujeito a bateria; iOS pouco confiável). Desenho provável: servidor agenda e envia push; celular pode fazer busca avulsa localmente. *(Avaliação preliminar, a confirmar no estudo.)*
- Python no celular é impraticável; isso só importaria se o motor rodasse no celular, o que D9 descartou.
- Achados do motor atual (Busca-rodas) que **não** devem ser repetidos: fetch síncrono dentro de `async`, erro de rede virando lista vazia, sem paginação, sem retry/backoff, `print` no lugar de logging, preço sem centavos, link ausente virando `#`.

## Resultado do estudo de TypeScript (2026-12-03)

Não são decisões: são achados do relatório `01-estudo-scraping-typescript.md`, com [V] verificado e [NV] não verificado.

- **Motor portável, anti-bot não.** Spec, parsing, extração e pipeline rodam em Node, CLI e WebView do Capacitor. A impersonation de TLS (`impit`, curl-impersonate) é binário nativo de desktop, então o desenho é um `Fetcher` injetável, com o anti-bot concentrado no Fetcher do servidor.
- **PoC-0 (uma requisição real à OLX) falhou nesta máquina:** `impit@0.14.9`, perfil chrome, Node 22.16, Windows, HTTP 403 com página de bloqueio da Cloudflare. É **inconclusivo**: faltou o A/B com `curl_cffi` no mesmo IP. A causa pode ser o IP, o perfil ou ambos.
- **robots.txt da OLX:** não há regra para as rotas de imóveis, mas há `Disallow` para os parâmetros de busca `o=` (paginação), `ps=`/`pe=`, `rs=`/`re=` e `sf=`. O Busca-rodas usa `ps/pe/rs/re`. Termos de Uso da OLX: **não verificados** (a página deu 403).
- **Clientes Node:** em Windows só o `impit` (Apache-2.0, padrão do Crawlee v4) tem binário pronto e API moderna. `CycleTLS` é GPL-3.0, `got-scraping` está EOL, `node-curl-impersonate` e `node-libcurl-impersonate` estão parados.
- **Celular:** PWA puro é bloqueado por CORS. Capacitor com HTTP nativo é plausível para busca sob demanda, condicionado à PoC-3. Monitoramento agendado no celular é só best-effort (WorkManager com mínimo de 15 min e sem rodar em Doze). Push confiável exige servidor.
- **Recomendação condicional:** TypeScript para motor e spec, independente da PoC. Fetcher de servidor: se o `impit` passar em 8 de 10 tentativas, igual ao `curl_cffi`, tudo em TypeScript; se só o `curl_cffi` passar, TypeScript mais um sidecar Python mínimo como Fetcher; se ambos falharem, o problema é o IP, não a linguagem.

## Resultado da PoC-1 (2026-12-03): `curl_cffi` contra a OLX Imóveis

Executada com autorização do usuário, a partir da máquina pessoal dele (D10/D17). Scripts e fixtures em `poc1/` (`poc1.py`, `analyze.py`, `fixtures/`). Ambiente isolado (venv no scratchpad), `curl_cffi` 0.17.0, Python 3.11. Quatro requisições, espaçadas de 7 a 11 s, listagem de aluguel de São Paulo e região.

| Caso | URL | Perfil | Resultado |
| --- | --- | --- | --- |
| A | caminho sem query | `chrome` | HTTP 200, 1,0 MB, sem bloqueio |
| B | caminho sem query | `chrome110` (o que o Busca-rodas usa) | HTTP 200, sem bloqueio |
| C | `?ps=1500&pe=4000` | `chrome110` | HTTP 200; o filtro de preço funciona na URL |
| D | `?o=2` | `chrome110` | HTTP 200; página 2 com anúncios diferentes (só 3 ids em comum com a página 1) |

**Conclusões**

- **O anti-bot passa com `curl_cffi`.** A PoC-0 com `impit` tinha dado 403 nesta máquina; com `curl_cffi` as quatro passaram. Logo o bloqueio anterior não foi o IP: foi o cliente ou o perfil. Isso sustenta a decisão pela stack Python (D7). Resultado de uma amostra pequena: não prova que continuará passando em volume ou ao longo do tempo.
- **Os dados estão estruturados no payload `self.__next_f`** (não há `__NEXT_DATA__`). Cada página traz um array `ads` com 57 itens, dos quais 51 têm `listId` único; o restante parece ser publicidade ou itens sem id (a confirmar).
- **Campos de imóveis disponíveis por anúncio:** `subject`, `priceValue`, `oldPrice`, `listId`, `url`, `location`, `locationDetails` (município, bairro, UF, DDD), `images`, `date`, `professionalAd`, `categoryName`, e a lista `properties` com `condominio`, `iptu`, `size` (área útil), `rooms`, `bathrooms`, `garage_spaces`, `real_estate_type`. Amostra em `poc1/fixtures/amostra_anuncio.json`.
- **`priceValue` é só o aluguel; condomínio e IPTU vêm em campos separados.** Exemplo: `priceValue` R$ 4.886, condomínio R$ 1.392, IPTU R$ 222. *(Correção, PoC-2: a PoC-1 sugeriu que o título traz o total. Isso vale só para alguns anúncios; ver "Resultado da PoC-2".)* Confirma o requisito de guardar aluguel, condomínio e IPTU separados e calcular o total.
- **Os preços vêm como texto** ("R$ 4.886"), então o normalizador de dinheiro precisa tratar o formato brasileiro.
- **Filtros por URL funcionam e a paginação também**, o que sustenta a política pragmática (D17). A cobertura que se perderia com a política estrita não precisou ser medida.
- **Limites desta PoC:** uma região, um dia, quatro requisições; não testei compra, outros tipos de imóvel, nem volume. A estabilidade do formato do payload é desconhecida.

## Resultado da PoC-2 (2026-12-03): extração e normalização a partir das fixtures

Sem novas requisições. Protótipo em `poc2/`: `olx-imoveis.yaml` (spec), `poc2.py` (extrator `rsc_json`, normalizadores nomeados, spec validada por Pydantic 2.14 e PyYAML 6.0), `validate.py` e `out/*.jsonl`. Roda nas quatro fixtures da PoC-1.

**O que funcionou**

- **Extração:** cada página rende 57 itens brutos, dos quais 7 são slots de publicidade, e 50 anúncios válidos com `id` único. Zero erros de normalização nas quatro páginas.
- **Preenchimento (página A, 50 anúncios):** link, título, aluguel, imagem, cidade, bairro, UF e data em 100%. Atributos: área 98%, quartos 98%, banheiros 98%, vagas 90%, condomínio 88%, IPTU 72%, tipo do imóvel 98%. Na página C (filtro de preço) IPTU sobe para 88% e área e quartos para 100%.
- **Atributos mapeados por dados.** Os nomes da OLX (`size`, `rooms`, `garage_spaces`, `condominio`, `iptu`) viram campos da vertical (`area_m2`, `quartos`, `vagas`...) por um mapa na spec, sem termo fixo no código. Isto responde ao problema original dos fallbacks de veículos (km, cor, motor) e valida o desenho de D2.
- **Normalizadores:** dinheiro no formato brasileiro com centavos, área, inteiro, data a partir de epoch. O `total_mensal` (aluguel + condomínio + IPTU) é calculado.
- **Spec YAML com Pydantic (D14):** a validação já pegou um erro real na primeira execução: o YAML lê `2026-12-03` como data, não texto. A spec precisa tipar `last_verified` como data.

**O que corrige a PoC-1**

- **O título do anúncio é texto livre do anunciante e não é confiável como fonte de preço.** Dos 18 anúncios da página A com valor mensal no título, 14 batiam com o total calculado e 4 divergiam. Os 4 casos: (a) título com preço de aluguel sem IPTU/condomínio (3 anúncios); (b) anúncio que oferece venda e aluguel (R$ 9.000,01 no título contra R$ 8.496 de aluguel). 32 dos 50 títulos nem trazem valor. Decisão de modelagem: **usar os campos estruturados (`priceValue`, condomínio, IPTU), nunca o título.**
- **Condomínio `0` aparece como valor** (R$ 0), distinto de ausente (nulo). O modelo deve preservar a diferença.

**Pontos de atenção**

- **Cobertura geográfica:** a listagem "são-paulo-e-regiao" traz anúncios de várias cidades (Santos, Americana...), não só da capital. O filtro de localização precisa ser aplicado depois.
- **Tipos observados:** apartamento padrão, casa em rua pública, loft/studio, casa em condomínio fechado, kitchenette, cobertura e um item de "aluguel de quartos". Só aluguel foi testado.
- **Itens repetidos entre páginas:** só 3 ids em comum entre as páginas 1 e 2, vindos provavelmente de destaques (`fixedOnTop`/`isFeatured`), a confirmar.
- **Limites:** uma região, um dia, 4 páginas. Compra (venda) e outros tipos de imóvel ainda não verificados.

## Resultado da PoC-3 (2026-12-03): compra e outros tipos

Cinco requisições à OLX com `curl_cffi` (perfil `chrome110`), espaçadas de 7 a 11 s: venda geral, venda de apartamentos, venda de casas, venda de terrenos e aluguel de apartamentos, todas sob `/imoveis/.../estado-sp/sao-paulo-e-regiao`. Scripts e fixtures em `poc3/` (`poc3.py`, `fixtures/`, `out/`). A extração reutilizou, sem mudança, a spec e o extrator da PoC-2.

| Caso | HTTP | Anúncios | Observação |
| --- | --- | --- | --- |
| venda geral | 200 | 50 | 37 apartamentos, 13 casas |
| venda apartamentos | 200 | 50 | todos apartamentos; nenhum id em comum com a venda geral |
| venda casas | 200 | 50 | todas casas (30 em rua pública, 20 em condomínio fechado) |
| venda terrenos | 200 | 50 | **conteúdo idêntico à venda geral** (mesmos ids, mesma ordem) |
| aluguel apartamentos | 200 | 50 | todos apartamentos |

**Conclusões**

- **O formato do payload é o mesmo para compra e aluguel.** O extrator e o mapa de atributos funcionaram sem alteração: zero erros de normalização, área, quartos, banheiros e vagas em 98 a 100%, condomínio em 96 a 100%, IPTU em 82 a 96%. A finalidade aparece no `real_estate_type` ("Venda - ..." ou "Aluguel - ...").
- **A spec da PoC-2 tem dois erros de modelagem que a PoC-3 expôs.** (1) O campo se chama `aluguel`, mas em venda `priceValue` é o preço de venda (R$ 100 mil a R$ 6,5 milhões). Deve ser `preco`, com a **finalidade** como campo separado (derivada de `real_estate_type` ou da URL). (2) O `total_mensal` (aluguel + condomínio + IPTU) só faz sentido para aluguel; para venda, soma valores de natureza diferente. A regra da vertical deve depender da finalidade.
- **Terrenos e comércio: não validados.** O caminho `/venda/terrenos/` devolveu a página de venda geral, então o slug usado não corresponde a uma categoria de terrenos (a causa é desconhecida: pode ser outro slug ou outra rota). Por isso o payload de terreno e de imóvel comercial continua sem verificação.
- **O recorte "são-paulo-e-regiao" é descartado pela OLX.** Todas as URLs foram redirecionadas para `.../estado-sp`, ou seja, o resultado cobre o **estado inteiro**, não a região. Não confirmei o mesmo redirecionamento nas páginas da PoC-1, porque a URL final não foi registrada; os anúncios de Santos e Americana nelas são coerentes com isso. Consequência: o filtro de cidade e bairro precisa ser aplicado depois da extração, ou por outro mecanismo da OLX ainda não investigado.
- **Tipos de categoria observados:** `Apartamentos`, `Casas` e um item `Aluguel de quartos`. Nenhum terreno, sala comercial ou galpão apareceu.
- **Limites:** uma região (o estado de SP), um dia, cinco páginas. Sem paginação, ordenação nem filtros por parâmetro em compra.

## Perguntas em aberto

- [x] Espaçamento dinâmico (D16): desenho do S2 confirmado (D35).
- [x] PoC-1 (`curl_cffi` contra a OLX Imóveis, a partir da máquina pessoal): executada em 2026-12-03, passou. Ver "Resultado da PoC-1".
- [ ] Repetir a verificação no equipamento final do servidor (PC de casa ou mini-servidor, D10), caso seja outra máquina ou outra rede.
- [x] Itens do array `ads` sem `listId`: são slots de publicidade (`advertisingId`); a spec os descarta com `require: [listId]`. Resta saber como a OLX marca anúncios patrocinados de verdade (`fixedOnTop`, `isFeatured`, `hasRealEstateHighlight`), para não gerar "novidades" falsas.
- [x] Anúncio que oferece venda **e** aluguel no mesmo item: o S1 conclui que são **dois anúncios** (dois `listId`, categorias 1001 e 1002, um preço cada). O S3 ainda prevê `finalidade = 'ambas'`. Ver divergências.
- [x] Formato do payload para compra, casas e apartamentos: igual ao de aluguel (PoC-3).
- [x] Terreno e imóvel comercial: o S1 achou as rotas, `/imoveis/terrenos` (1100) e `/imoveis/comercio-e-industria` (1120), categorias irmãs de venda. O payload delas segue não verificado (exige requisição).
- [x] Cidade e bairro na OLX: o S1 conclui que **não há filtro** no payload (só estado). O filtro pós-extração (D20) permanece.
- [x] Spec da PoC-2 corrigida em 2026-12-04: `preco_venda` e `preco_aluguel` (D19), `total_mensal` só para aluguel; finalidade por `listingCategoryId` (D32).
- [ ] Interface: PWA (D22) mantida; a escolha entre PWA apenas e app nativo segue **em aberto** por decisão do usuário.
- [x] Geografia: só Brasil no MVP (D23).
- [x] Licença: Apache-2.0 (D25).
- [x] Nomes dos pacotes Python: os do S4 (D31).
- [x] Versões do front: portar primeiro com as atuais (D33).
- [x] Regra de anonimização do payload das fixtures (D26): D41.
- [x] Finalidade mista e regra de finalidade: D32 (`listingCategoryId`, dois anúncios, sem `ambas`).
- [x] Confirmações S2-2 a S2-10 (D35) e C1 a C14 do S3 (D36).
- [x] DDL tipado (D37) e ajustes de tipo e correções (D38): unifica as tabelas de saúde da fonte.
- [x] Texto original do tipo do imóvel: gravado em `atributos_json` (D39).
- [x] `oferta.anunciado_em`: mantém o nome, genérico sobre o anúncio (D40).
- [x] Segunda vertical: só depois do MVP (D34).
- [x] "Caso a caso" vale apenas para o robots.txt (D24).

## Próximos passos

1. ~~Concluir o estudo de scraping em TypeScript.~~ Concluído.
2. ~~Decidir a política do robots.txt e autorizar a PoC-1.~~ Feito (D17).
3. ~~Executar a PoC-1.~~ Concluída: passou. ~~PoC-2~~ (extração e normalização): concluída. ~~PoC-3~~ (compra, casas, apartamentos): concluída; terrenos e comercial ficaram sem verificação. Próximo: investigar como filtrar por cidade e bairro e qual é a rota de terrenos e comercial (olhando a estrutura da própria página salva, antes de novas requisições), e então corrigir a spec.
4. (Adiado) Mecanismo de acesso pela internet (D11).
5. ~~Atualizar as questões em aberto e as premissas do PRD com D4 a D8 e com o resultado do estudo.~~ Feito no PRD (rev. 13).
6. Só então iniciar o bootstrap do repositório novo.

## Histórico de alterações

- 2026-12-03: criação do registro; D1 a D8 lançadas.
- 2026-12-03: salvas nesta pasta as cópias em Markdown do PRD (`prd.md`) e do doc de análise (`analise-e-planejamento-inicial.md`).
- 2026-12-03: PRD atualizado no Claude Docs: requisitos do motor (M1 a M15) e de imóveis (I1 a I13), não funcionais, riscos, premissas, nova seção "Decisões tomadas" e questões em aberto reduzidas a 9 itens.
- 2026-12-03: consolidação: D18 a D20 lançadas a partir das PoCs; referências às pastas `poc1/`, `poc2/`, `poc3/`; seção final "Próximo passo para estudo".
- 2026-12-03: PoC-3 concluída (venda e aluguel, casas e apartamentos: mesmo payload, 5 requisições, todas HTTP 200); terrenos devolveu a venda geral; "são-paulo-e-regiao" redirecionado para o estado inteiro; spec da PoC-2 precisa de `preco` e `finalidade`.
- 2026-12-03: PoC-2 concluída (extrator rsc_json + spec YAML/Pydantic, 50 anúncios por página, 0 erros); corrigido o achado da PoC-1 sobre o título (texto livre, não confiável); itens sem `listId` identificados como publicidade.
- 2026-12-03: PoC-1 executada e aprovada (`curl_cffi`, 4 requisições, todas HTTP 200); payload com condomínio, IPTU, área, quartos, banheiros e vagas confirmado; fixtures salvas em `poc1/`.
- 2026-12-03: D14 confirmado (YAML); D17 lançada (política pragmática para a OLX, `robots_policy` configurável por fonte); removida a pergunta de conformidade com o robots.txt.
- 2026-12-03: D11 passa a "adiado, foco na web local"; D14 (spec em YAML), D15 (ferramentas Python aprovadas) e D16 (espaçamento dinâmico, proposto) lançadas.
- 2026-12-03: D7 decidido (stack Python + React, a mesma do Busca-rodas); D8 reescrita; D9 a D13 lançadas (busca no servidor, servidor em casa, acesso pela internet, SQLite, monorepo por diretórios). Perguntas novas: mecanismo de acesso, formato da spec, ferramentas Python.
- 2026-12-03: estudo de TypeScript concluído; D7 passa a "estudo concluído, aguardando PoC-1"; adicionados achados do estudo e duas perguntas em aberto (conformidade com robots.txt e autorização da PoC-1).

- 2026-12-04: sincronização com os docs. PRD (rev. 13) confere com D1 a D20. Doc de análise (rev. 7) segue sem D7 a D20, como esperado. Divergências listadas abaixo.

- 2026-12-04: D18 e D19 confirmadas pelo usuário. D19 redefinida: dois campos de valor (`preco_venda`, `preco_aluguel`) em vez de `preco` + `finalidade`.
- 2026-12-04: PoC-2 atualizada para D19 (`poc2.py`, `olx-imoveis.yaml`, `validate.py`). Fixtures de aluguel da PoC-1: `preco_aluguel` em 98% a 100% dos itens; total e divergência com o título iguais aos de antes. Fixtures de venda da PoC-3: `preco_venda` em 100%, sem `total_mensal`. Saídas em `poc2/out/`.
- 2026-12-04: PRD (Claude Docs, rev. 17) atualizado: requisito I4 com `preco_venda` e `preco_aluguel`; linha de modelagem na seção de decisões; pergunta de modelagem removida das questões em aberto.
- 2026-12-04: D21 a D24 lançadas (repositório `Scraper-Imoveis`, PWA com escolha em aberto, só Brasil, caso a caso apenas para o robots). Estudos S1 a S4 delegados em paralelo a subagentes; relatórios previstos em `02-estudo-olx-localizacao-e-categorias.md`, `03-estudo-espacamento-e-falhas.md`, `04-estudo-modelo-de-dados-sqlite.md` e `05-estudo-portar-e-monorepo.md`.
- 2026-12-04: estudos S1 a S4 concluídos (relatórios 02 a 05). Resultados, pendências de confirmação e divergências entre eles registrados nas seções "Estudos S1 a S4" e "Divergências entre os estudos".
- 2026-12-04: D25 a D30 lançadas (licença Apache-2.0, fixtures reduzidas e anonimizadas, `geo_br` no motor em diretório separado, `npm`, token em `localStorage`, `municipios.json` como está); D31 (nomes dos pacotes) em aberto.
- 2026-12-04: D31 decidida: nomes dos pacotes do S4.
- 2026-12-04: PRD (Claude Docs, rev. 26) atualizado com D21 a D31 e os resultados de S1 a S4 (tabela de decisões completa, questões em aberto reescritas, requisitos M9, M15, I1, I4 e I13 ajustados); doc de análise (rev. 8) ganhou a seção "Atualização de 2026-12-04". Cópias locais `prd.md` e `analise-e-planejamento-inicial.md` regeradas.
- 2026-12-05: D32 a D34 lançadas (finalidade pela `listingCategoryId` na OLX, front com as versões atuais, segunda vertical depois do MVP). Anonimização das fixtures em discussão.
- 2026-12-05: D32 confirmada pelo usuário (finalidade por `listingCategoryId`, dois anúncios, sem `ambas`). `poc2.py` e `olx-imoveis.yaml` atualizados (campo `categoria_id`) e reexecutados sobre as 9 fixtures, sem novas requisições: 1 item mudou (aluguel sem `tipo_imovel` ganhou preço).
- 2026-12-05: PRD (Claude Docs, rev. 29) atualizado com D32 a D34: requisitos I1, I4 e I13, três linhas novas na tabela de decisões, quatro questões saem das em aberto. A cópia local `prd.md` (rev. 26) ficou defasada e precisa ser regerada.
- 2026-12-05: D35 e D36 decididas pelo usuário (confirmação em bloco das recomendações do S2 e do S3). Falta unificar as tabelas de saúde da fonte. PRD local `prd.md` regerado com D32 a D36.
- 2026-12-05: proposta de DDL único para a saúde da fonte (`fonte_saude`, `dominio_espacamento`, `requisicao_log`, status `pulada` em `verificacao`) escrita em `06-proposta-saude-da-fonte.md`; DDL executado no SQLite 3.53 sem erro. Aguarda aprovação.
- 2026-12-07: `07-dicionario-de-dados.md` criado (cada coluna das 12 tabelas, o que o `STRICT` garante e o que é execução pulada). Aponta 2 pendências no DDL: remover `ambas` do `CHECK` de `oferta.finalidade` (D32) e acrescentar `pulada` a `verificacao.status` (depende da aprovação do 06).

- 2026-12-05: a pedido do usuário, DDL revisado com tipagem mais forte (D37, proposto): `vertical`, `dominio`, `fonte` com URL, spec e schema, `fonte_saude`, `requisicao_log`, `tipo_imovel`, datas e UF conferidas, frequência em minutos. Spec da PoC-2 ganhou `name`, `base_url` e o mapa `enum` de tipo do imóvel. Arquivos em `ddl-v2/`; a proposta anterior só de saúde da fonte foi removida.
- 2026-12-07: DDL tipado avaliado a pedido do usuário (testes contra a migração: monitoramento aceitava fonte de outra vertical, `hora_diario` aceitava `29:59`, `url_base` aceitava `httpx://`, hashes sem conferir hexadecimal). D37 aprovada e D38 decidida: hora do dia em minutos, `CHECK` mais estrito, 4 gatilhos para a I10. `07-dicionario-de-dados.md` reescrito para as 16 tabelas do DDL tipado. PRD (Claude Docs e `prd.md`) atualizado com D37 e D38.
- 2026-12-07: D39 decidida pelo usuário (`tipo_imovel_bruto` em `atributos_json`). `repo.py` passa a levar para `atributos_json` todo atributo da spec sem coluna própria; 2 testes novos em `verificar.py` (101/101).
- 2026-12-07: D40 decidida pelo usuário (`anunciado_em` não é renomeada).
- 2026-12-07: proposta D41 (anonimização das fixtures) escrita em `08-proposta-anonimizacao-fixtures.md`, a partir da leitura das 9 fixtures atuais, sem requisição nova. Aguarda aprovação.
- 2026-12-07: D41 aprovada pelo usuário (anonimização das fixtures).
- 2026-12-07: fatia S0 do bootstrap iniciada. O repositório `Scraper-Imoveis` passou a ficar em `D:DesenvProjetosScraper-seacher` (antes, esta pasta era `Plan v1`, agora `docs/plano/`); commit local na ramificação `chore/s0-decisoes-e-licenca` com LICENSE Apache-2.0, NOTICE, README, `.gitignore`, `.gitattributes` e o protocolo em `docs/decisoes/README.md`. HTML bruto das fixtures e saídas das PoCs ficam fora do git. **Não enviado ao GitHub.**

## Divergências entre docs e registro (2026-12-04)

- ~~**Spec da PoC-2**~~ (`poc2/olx-imoveis.yaml`) corrigida em 2026-12-04 para `preco_venda` e `preco_aluguel`, conforme D19. Reexecutada, sem novas requisições à OLX.
- ~~**PWA:**~~ Alinhado em 2026-12-04: o PRD tem a linha "Interface" na tabela de decisões e a pergunta de interface nas questões em aberto, ambas consistentes com D22.
- ~~**D18 e D19** estão marcados aqui como "a confirmar pelo usuário", mas o PRD os trata como requisitos (I5 e I4).~~ Confirmados pelo usuário em 2026-12-04.
- **PRD, seção Riscos:** "9 de 9 requisições" soma as PoC-1 (4 requisições) e PoC-3 (5). A frase não deixa isso claro.
- ~~**Estudo S1 em andamento**~~ Concluído em 2026-12-04: `02-estudo-olx-localizacao-e-categorias.md`.

## Estudos S1 a S4 (concluídos em 2026-12-04)

Quatro subagentes em paralelo, sem nenhuma requisição à OLX. Relatórios nesta pasta.

| Estudo | Relatório | Resultado principal | Pendências |
| --- | --- | --- | --- |
| S1 localização e categorias da OLX | `02-estudo-olx-localizacao-e-categorias.md` | O payload só conhece o estado (sem filtro de cidade ou bairro; links de cidade só no rodapé SEO com slugs editoriais). Terrenos (1100), comércio (1120), lançamentos (1140) e temporada (1080) são categorias irmãs de venda, e `/venda/terrenos/` caiu na venda geral porque a OLX ignora segmento desconhecido. "Venda e aluguel" no mesmo anúncio são dois anúncios. Há `totalOfAds` e `pageSize` 50, sem total de páginas; `lastBumpAgeSecs > 0` marca anúncio ressuscitado | 7 requisições numa rodada, só com autorização (cidade do rodapé, região, terrenos, comércio, `o=101`, faixa estreita, slug inventado); slug de bairro e ordenação o usuário copia do navegador |
| S2 espaçamento e falhas (D16) | `03-estudo-espacamento-e-falhas.md` | 8 tipos de falha; 403 e página de bloqueio nunca retentados; 429 só com `Retry-After` até 120 s; atraso por domínio 7 s mais jitter de 0 a 4 s; disjuntor por fonte (403: 2 seguidos, 429: 3, rede: 5; pausa de 30 min dobrando até 6 h); `totalOfAds` separa zero legítimo de falha silenciosa; 21 testes passando no scratchpad | S2-2 a S2-10: valores iniciais, código de saída 0/1/2, push só na abertura do disjuntor, `strict` e `ignore` do robots, falha do robots.txt, `--state-file`; rodada futura para medir latência |
| S3 modelo de dados SQLite | `04-estudo-modelo-de-dados-sqlite.md` | DDL validado (9 tabelas STRICT, 13 índices), dinheiro em centavos, `total_mensal_cent` gerado só a partir do aluguel, `oferta` deduplicada (723 linhas contra 180.000 em 30 dias simulados), regras de novidade, queda de preço, sumiço e retenção provadas por script (98 de 98) | C1 a C14, em especial C2 (finalidade mista), C5 (exclusão com motivo) e C14 (extrair `oldPrice` e flags) |
| S4 portar e monorepo | `05-estudo-portar-e-monorepo.md` | Quase nada do Busca-rodas vem intacto (só proximidade, `municipios.json` e hooks de município); pacotes `scraper_engine`, `scraper_platform`, `scraper_imoveis` (`platform` colide com a stdlib); front PWA com vite-plugin-pwa; Apache-2.0 recomendada; 11 fatias de bootstrap e 38 issues | 8 perguntas na seção 7 do relatório (licença, fixtures, geografia em plugin ou pacote, npm ou pnpm, token, origem de `municipios.json`, nomes) |

## Divergências entre os estudos (2026-12-04)

- ~~**Finalidade mista:**~~ Resolvido pela D32 (dois anúncios, sem `ambas`). Antes: o S1 conclui que são dois anúncios; o S3 prevê `finalidade = 'ambas'` e a perda do segundo preço (C2). Os fatos coincidem (cada anúncio traz um preço só), a leitura difere. Se o S1 estiver certo, `ambas` e o requisito I13 do PRD saem.
- ~~**Regra de finalidade:**~~ Resolvido pela D32 (`listingCategoryId`). Antes: havia três propostas: prefixo de `tipo_imovel` (poc2.py hoje), derivada dos preços estruturados (S3) e `listingCategoryId` (S1). Escolher uma. O `listingCategoryId` é campo estruturado, coerente com D18.
- ~~**Estado de saúde da fonte:**~~ Proposta de unificação na D37. Antes: o S2 propõe as tabelas `source_health`, `domain_pacing` e `request_log`; o S4 propõe `fonte_estado`; o DDL do S3 não tem nenhuma. Unificar no DDL.
- **Correções ao registro:** os "3 ids repetidos" entre as páginas 1 e 2 da PoC-1 são 2 (S1 e S3), na cauda da página 1 e na cabeça da página 2, sem flag. O campo `anunciado_em` da PoC-2 é a data da última renovação, não a de publicação; o nome fica, por ser genérico (D40).
- **Spec da PoC-2** não extrai `oldPrice`, `isFeatured`, `hasRealEstateHighlight`, `fixedOnTop` nem `lastBumpAgeSecs` (S1 e S3 C14).

## Próximo passo para estudo

*(Concluído em 2026-12-04: S1 a S4 entregues. Ver a seção "Estudos S1 a S4".)*

**Estudo S1: como a OLX codifica localização e categorias, a partir das páginas já salvas (sem novas requisições).**

Por que este primeiro: é o que mais bloqueia o produto. Sem filtrar por cidade e bairro, cada busca devolve o estado inteiro (D20), e sem a rota correta de terrenos e comércio a vertical cobre só apartamentos e casas.

Perguntas a responder, nesta ordem:

1. Onde a OLX expõe, nas fixtures de `poc1/fixtures/` e `poc3/fixtures/`, os filtros de localização (links de cidades e bairros, `breadcrumb`, `filters`, lista de categorias, slugs de região)? Qual é o formato do slug de uma cidade e de um bairro?
2. Qual é a rota de terrenos e de imóveis comerciais? Os links de categoria presentes na própria página devem indicar o slug certo.
3. Como a OLX marca anúncios destacados ou patrocinados (`fixedOnTop`, `isFeatured`, `hasRealEstateHighlight`), e como isso explica os 3 ids repetidos entre as páginas 1 e 2 da PoC-1?
4. Como aparece um anúncio que oferece venda e aluguel no mesmo item (caso visto na página A da PoC-1) e o que o distingue no payload?
5. Existe no payload o total de resultados e a indicação de última página (para decidir o `stop_when` da paginação)?

Critério de conclusão: um documento `02-estudo-olx-localizacao-e-categorias.md` nesta pasta, com as respostas, os trechos de payload que as sustentam e a lista do que ainda exigiria requisição nova.

**Estudos seguintes, em ordem de prioridade**

- **S2:** desenho do espaçamento dinâmico (D16) e do tratamento de falhas (429, 403, página vazia), com base no comportamento observado.
- **S3:** modelo de dados de imóveis para SQLite: histórico de preço, finalidade, favoritos e exclusões por monitoramento, identidade do anúncio (`listId`) e reaparecimento.
- **S4:** o que portar do Busca-rodas (scheduler, store, notificações, `municipios.json`) e como organizar `engine/`, `platform/`, `verticals/` e `web/` no monorepo, antes do bootstrap.

**Depois do S1:** corrigir a spec da PoC-2 (`preco`, `finalidade`, `total_mensal` só para aluguel) e, se as respostas pedirem, fazer uma única rodada nova de requisições, com autorização, para os casos que as fixtures não cobrirem.
