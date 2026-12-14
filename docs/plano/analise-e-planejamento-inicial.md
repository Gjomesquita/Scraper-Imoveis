# Motor de scraping agnóstico — análise e planejamento inicial

> Cópia em Markdown do doc do Claude Docs, salva em 2026-12-04 (revisão 8).
> **As seções acima registram o estado anterior às decisões D7 a D20**; a seção final "Atualização de 2026-12-04" resume D7 a D31 e os estudos S1 a S4. A referência atual é `00-decisoes.md`.

> **Nota (2026-12-07):** os códigos de saída do item 7 foram superados pela D53 (1 parcial, 2 falha) e os argumentos do CLI pela D54. Ver `docs/decisoes/`.

## Contexto e decisões

O Busca-rodas (busca de veículos) serviu de base para uma análise; daí saiu a decisão de construir, em um repositório novo, um motor de scraping agnóstico de domínio e, sobre ele, o produto de busca de imóveis.

- **Origem:** Busca-rodas, monolito com backend Python/FastAPI (`Scraper/`) e front React + Vite + Mantine (`web-interface/`).
- **Novo repositório:** o produto novo nasce separado, para ser mais robusto, enquanto o Busca-rodas continua evoluindo por conta própria. Nada será refatorado no Busca-rodas por causa deste projeto.
- **Motor standalone:** o motor de scraping deve rodar sozinho (CLI emitindo JSONL, sem FastAPI nem SQLite) e servir a outros assuntos além de imóveis.
- **Primeiro produto:** busca e monitoramento de imóveis, aluguel e compra.
- **Bugs de preço:** corrigidos no Busca-rodas pela [PR #12](https://github.com/Gjomesquita/Busca-rodas/pull/12), mergeada em 2026-12-04. A seção de achados mostra o que continua aberto.

## Arquitetura atual do Busca-rodas

São dois serviços em `docker-compose`: a API Python (cerca de 3,7 mil linhas) e o front React. O domínio é bem modelado, e os conceitos abaixo valem para qualquer vertical.

| Módulo | Responsabilidade |
| --- | --- |
| `api.py` | Rotas FastAPI: monitoramentos, ofertas, verificações, notificações, busca avulsa |
| `scheduler.py` | APScheduler, um job por Monitoramento, lock por Fonte, falha parcial tolerada |
| `offer_store.py` + `db.py` | Domínio e persistência SQLite (schema v4), favoritos e exclusões por Monitoramento |
| `engines/` | Scraping: fetch, seletores CSS vindos de `site_patterns.json`, extração de campos |
| `localizacao.py` | Normaliza cidade, UF e região; lê o payload interno da OLX |
| `notification_service.py` | Web Push (VAPID) |

**Glossário de domínio**

- **Anúncio:** publicação original, com identidade estável pelo link.
- **Oferta:** foto do anúncio em um instante, com o preço daquele momento.
- **Verificação:** uma execução do scraper.
- **Novidade:** anúncio visto pela primeira vez em um Monitoramento.
- **Monitoramento:** busca salva com frequência, notificação e lista próprias.

A fronteira entre motor e resto do sistema é estreita: `scrape_site(fonte, params) -> list[dict]`. O store só exige `link`, `titulo` e `site`.

## Acoplamento a veículos

O acoplamento está concentrado em poucos pontos; scheduler, store, notificações e a lógica de localização são reaproveitáveis quase como estão.

| Ponto | Onde | Problema |
| --- | --- | --- |
| Fallbacks de atributos (km, cor, motor, portas, câmbio, ano) | `info_extract_helper.py:88-99` | Substring fixa no código, com falsos positivos ("cc", "cor", "1.0"); o `detail_fields` declarativo existe, mas nenhum site o usa |
| Parâmetros marca, modelo, ano | `pattern_manager.py:32-38` | Lista fixa; parâmetro novo exige mudar código |
| Slots especiais da OLX | `pattern_manager.py:48-54` | `modelo_path` e `preco_min=0` embutidos no código |
| `data_leilao` fixo na saída | `info_extract_helper.py:18` | Conceito de leilão, não de veículo, vira coluna no banco |
| `modelo` injetado no resultado | `adaptive_scraper.py:103` | Ninguém lê o campo |
| Colunas fixas de parâmetros | `db.py:51-58` | `marca`, `modelo NOT NULL`, `ano_*`; imóveis não cabem |
| Validação de params | `api.py:65-80` | Exige `modelo` e campos de veículo |
| Todas as fontes para todos os monitoramentos | `scheduler.py:260` | Sem filtro por vertical |
| Enriquecimento de localização dentro do motor | `adaptive_scraper.py:9,108` | Pós-processamento do Brasil embutido no motor |
| Front | `VehicleCard.jsx`, `FilterBar.jsx`, formulários | Campos e textos de veículo |

## Achados do motor de scraping

Os bugs de preço foram corrigidos pela PR #12; continuam abertos os problemas de erro silencioso, bloqueio do event loop e falta de paginação. Referências de linha são do código anterior à PR.

| Achado | Detalhe | Status |
| --- | --- | --- |
| Card sem preço descartado | `_apply_fallback_strategies` chamada e nunca definida; preço ausente gerava `TypeError` | Corrigido na PR #12 |
| Push perdido com novidade sem preço | `None > 0` levantava `TypeError` | Corrigido na PR #12 |
| Estrela errada na lista do Monitoramento | Item devolvia a coluna global | Corrigido na PR #12 |
| Qualquer exceção em um campo derruba o card | `_extract_info` envolve tudo em um `try` e devolve `None` sem log | Aberto |
| Link ausente vira `#` | Todos esses cards colapsam em um anúncio | Aberto |
| Parâmetro opcional ausente causa `KeyError` | Derruba o site inteiro naquela execução | Aberto |
| Erro de rede ou bloqueio vira `[]` | O scheduler só registra falha se a fonte levanta exceção; 403 aparece como "execução ok, 0 ofertas" | Aberto |
| `requests.get` síncrono em `async def` | Bloqueia o loop da API e do scheduler (`adaptive_scraper.py:41`) | Aberto |
| Sem paginação | Só a página 1 | Aberto |
| Preço perde os centavos | `split(',')[0]` | Aberto |
| Sem retry, backoff, timeout explícito | Só aceita status 200 | Aberto |
| Debug HTML sempre gravado, `print` no lugar de logging | Sem flag, depende do cwd | Aberto |
| Seletores só CSS, sem JSON embutido | A OLX tem todos os campos no payload, mas só a localização o usa | Aberto |
| Testes quase inexistentes no motor | Só `test_localizacao.py`, com HTML sintético | Parcial (a PR #12 adicionou testes de extração de preço) |

**Contrato.** Entrada: lista de blocos de busca com `modelo`, `marca`, `ano_*`, `preco_*`, `localizacao`. Saída: `titulo`, `link`, `preco`, `localizacao`, `imagem`, `detalhes`, `data_leilao`, `site`, `modelo`, `cidade`, `bairro`, `uf`. O mínimo que o store exige é `link`, `titulo` e `site`.

**Atenção:** a PR #10 do Busca-rodas (dedup de oferta, schema v5) ainda está aberta e pode mexer em `listar_anuncios`.

## Design proposto

O motor passa a ser dirigido por duas especificações separadas: a **fonte** (como buscar e extrair) e a **vertical** (o que a entidade significa).

1. **Source spec** (JSON ou YAML, uma por fonte): `fetch` (impersonate, headers, rate limit, retry), `request` (builder de URL com mapeamento `param → path/query`, transformações e `omit_if_null`), `extract` (`css`, `embedded_json`, `rsc_json`, `json_api`), `fields` (com `attr`, cadeia de `parse` e `type`) e `paginate`.
2. **Vertical** (arquivo separado, sem conhecer sites): `search_params` com tipos, `fields`, chave de dedupe e um `attribute_classifier` declarativo, que substitui os fallbacks fixos. Para imóveis: m², quartos, suítes, vagas, condomínio, IPTU.
3. **Interfaces mínimas:** `Fetcher`, `Extractor`, `Normalizer`, `Postprocessor`, `Pipeline`. O fetch é assíncrono e não bloqueia o loop.
4. **Contrato de saída genérico:** `{id, link, titulo, preco, imagem, localizacao, fonte, vertical, atributos:{...}, extras:{...}, coletado_em}`. Obrigatórios: `link`, `titulo`, `fonte`.
5. **Resultado com estatísticas e erros** (páginas, containers vistos, descartados por motivo, status HTTP) no lugar de `[]` silencioso.
6. **Localização como plugin:** o que é geografia do Brasil vira normalizador opcional (`geo_br`); o parser do payload da OLX vira um extrator `rsc_json` genérico, configurado por `items_path`. O motor não importa o módulo.
7. **Standalone:** `scrape --spec x.json --params y.json` emite JSONL em stdout, logs e estatísticas em stderr, código de saída 0 (ok), 1 (erro total) ou 2 (parcial). Dependências do núcleo: `curl_cffi`, parser HTML, JSONPath, validação de schema.

## Plano para o novo repositório

Como o produto nasce em um repositório novo, o plano deixa de ser uma refatoração em passos que preservam o comportamento e passa a ser uma construção em camadas, portando do Busca-rodas só o que serve. Esta ordem é uma proposta para validar.

1. **Bootstrap do repo:** estrutura `engine/`, `platform/`, `verticals/`; empacotamento; CI com testes.
2. **Fixtures reais:** capturar HTML dos 5 sites do Busca-rodas e das primeiras fontes de imóveis; golden files do motor.
3. **Núcleo do motor:** spec validada, fetch assíncrono com retry e rate limit, extrator CSS, normalizadores (preço com centavos), pipeline com estatísticas e erros explícitos, logging.
4. **Extratores JSON e paginação:** `embedded_json`, `rsc_json`, `json_api`; paginação com `stop_when`.
5. **Vertical de imóveis:** schema, classificador de atributos, primeira fonte (OLX Imóveis) com aluguel e compra.
6. **CLI standalone:** JSONL, códigos de saída, testes de ponta a ponta com `FakeFetcher`.
7. **Plataforma:** monitoramentos, histórico, novidades e notificações, com `parametros_json` e coluna `vertical` desde o início.
8. **Front** dirigido por schema, e novas fontes.

**O que portar do Busca-rodas:** o modelo de domínio e o glossário, a lógica de novidade por Monitoramento, favoritos e exclusões escopados, o scheduler com lock por fonte, o Web Push, `municipios.json` e a proximidade por cor, e os testes como referência de comportamento.

**O que reescrever:** o motor inteiro (fetch síncrono, extração com fallbacks fixos, builder de URL), o schema de parâmetros e o contrato de saída.

**Riscos:** bloqueio de IP ao paginar (rate limit por domínio junto com a paginação); portais de imóveis que exigem renderização JS ou têm anti-bot; duplicatas do mesmo imóvel entre fontes, que o link sozinho não resolve; ética e termos de uso dos sites raspados (ver PRD).

## Atualização de 2026-12-04

As decisões D7 a D31 e os estudos S1 a S4 superam partes deste doc; o registro completo e atual é o `00-decisoes.md`, e o PRD traz os requisitos. O plano em oito passos acima foi substituído pelo plano de 11 fatias do estudo S4.

**O que foi decidido**

- **Stack e execução:** Python (FastAPI) e React com Vite e Mantine; todas as buscas rodam no servidor, no PC de casa ou em um mini-servidor; o celular é só cliente (D7 a D11). Nas PoCs, `curl_cffi` passou 9 de 9 requisições à OLX e o `impit` (Node) tomou 403 na mesma máquina.
- **Interface e escopo:** PWA, com a escolha final entre PWA e app nativo em aberto (D22); só Brasil no MVP (D23).
- **Repositório:** `Scraper-Imoveis`, licença Apache-2.0, pacotes `scraper_engine`, `scraper_platform` e `scraper_imoveis` (D21, D25, D31).
- **Dados:** banco SQLite; spec das fontes em YAML validada por Pydantic; saída em JSONL; só campos estruturados do anúncio; preços em `preco_venda` e `preco_aluguel` (D12, D14, D18, D19).
- **Motor e front:** geografia do Brasil como plugin dentro do motor, em diretório separado; `npm` no front; token no `localStorage`; fixtures de teste reduzidas e anonimizadas (D26 a D29).
- **robots.txt:** política pragmática para a OLX, com `robots_policy` por fonte; "caso a caso" vale só para o robots (D6, D17, D24).

**O que os estudos concluiram**

- **S1, OLX:** não há filtro de cidade ou bairro (só estado); terrenos e comércio são categorias próprias; "venda e aluguel" são dois anúncios; `totalOfAds` existe, mas não o total de páginas.
- **S2, falhas:** 8 tipos de falha, 403 nunca retentado, espaçamento de 7 s mais jitter por domínio, disjuntor por fonte; `totalOfAds` separa zero legítimo de falha silenciosa.
- **S3, dados:** DDL em SQLite validado, `oferta` guardada só quando o estado muda, regras de novidade, queda de preço e sumiço provadas por script.
- **S4, monorepo:** quase nada do Busca-rodas vem intacto; 11 fatias de bootstrap e 38 issues sugeridas.

**Ainda em aberto:** confirmações dos estudos S2 e S3, finalidade mista e regra de finalidade, versões do front, regra de anonimização das fixtures e a rodada de requisições à OLX.
