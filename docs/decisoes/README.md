# Decisões

## Protocolo

1. **Toda decisão que muda o rumo do projeto é registrada**, com número, data, estado (`Proposto`, `Decidido`, `Substituído`) e o motivo.
2. **O histórico até o bootstrap** (D1 a D41) está em [`../plano/00-decisoes.md`](../plano/00-decisoes.md), junto com a evidência das PoCs e os estudos S1 a S4. É um registro histórico: não se reescreve, só se acrescenta.
3. **Decisões novas** vão para um arquivo próprio nesta pasta, `NNNN-titulo-curto.md` (numeração a partir de `0042`, para seguir a sequência D42, D43...), no formato:

   ```markdown
   # D42: título

   - Data: AAAA-MM-DD
   - Estado: Proposto | Decidido | Substituído por D<n>

   ## Contexto
   ## Decisão
   ## Consequências
   ```

4. **Uma decisão substituída não é apagada:** o estado muda para `Substituído por D<n>` e a nova cita a antiga.
5. **Quem decide** é o autor do projeto. Estudos e propostas (por pessoa ou por agente) entram como `Proposto` até a aprovação.
6. **O PRD** ([`../plano/prd.md`](../plano/prd.md)) resume o estado atual; se divergir do registro, o registro vale.

## Decisões da fatia S0

As quatro que o plano de bootstrap exige antes do código, todas já decididas:

| Tema | Decisão | Onde |
| --- | --- | --- |
| Licença | Apache-2.0 (D25) | [`LICENSE`](../../LICENSE), [`NOTICE`](../../NOTICE) |
| Nomes dos pacotes Python | `scraper_engine`, `scraper_platform`, `scraper_imoveis` (D31) | registro, D31 |
| Política de fixtures | payload reduzido e anonimizado (D26, regra completa na D41) | [`../plano/08-proposta-anonimizacao-fixtures.md`](../plano/08-proposta-anonimizacao-fixtures.md) |
| Protocolo de `docs/` | este arquivo | |

## Pendências conhecidas (do registro)

- Interface: PWA mantida (D22); PWA apenas ou app nativo segue em aberto.
- Rodada autorizada de requisições à OLX (terrenos, comércio, cidade, latência).
- Banco: tirar as colunas `monitoramento.referencia_cidade` e `referencia_uf`, sem uso desde a D119 (migração nova; a `0001_inicial.sql` não se edita, D103).

## Decisões a partir da D42

| # | Título | Estado |
| --- | --- | --- |
| D42 | [Nomes das distribuições do workspace](0042-nomes-das-distribuicoes.md) | Decidido |
| D43 | [Vite na versão mais atual, React e Mantine nas do Busca-rodas](0043-versao-do-vite.md) | Decidido |
| D44 | [Build backend `hatchling` e versões do Python](0044-build-backend-e-python.md) | Decidido |
| D45 | [O redutor de fixtures fica em `scripts/`](0045-redutor-de-fixtures-em-scripts.md) | Decidido |
| D46 | [O golden é a saída do engine sobre as fixtures reduzidas](0046-golden-sobre-fixtures-reduzidas.md) | Decidido |
| D47 | [Dependências de runtime do engine na S2](0047-dependencias-do-engine.md) | Decidido |
| D48 | [O engine emite o preço bruto; a finalidade é da vertical](0048-preco-bruto-no-engine.md) | Decidido |
| D49 | [O schema da vertical é validado pelo engine](0049-schema-da-vertical-no-engine.md) | Decidido |
| D50 | [Comparação de cidade e bairro no pós-processador da vertical](0050-filtro-de-localizacao-na-vertical.md) | Decidido |
| D51 | [Formato do item final da vertical de imóveis](0051-formato-do-item-da-vertical.md) | Decidido |
| D52 | [Os nomes do item da vertical seguem o dicionário de dados](0052-nomes-do-item-seguem-o-dicionario.md) | Decidido |
| D53 | [Códigos de saída do CLI seguem o S2 (D35)](0053-codigos-de-saida-do-cli.md) | Decidido |
| D54 | [Argumentos do CLI `scrape` na S4](0054-argumentos-do-cli-na-s4.md) | Decidido |
| D55 | [O CLI do engine descobre a vertical por *entry point*](0055-descoberta-de-vertical-por-entry-point.md) | Decidido |
| D56 | [`RunResult` ganha o desfecho (`outcome`) do S2](0056-desfecho-da-run.md) | Decidido |
| D57 | [Na S4 o CLI só busca URLs `file://`](0057-arquivo-fetcher-antes-da-s5.md) | Decidido |
| D58 | [O teste ponta a ponta do CLI ignora `coletado_em`](0058-coletado-em-fora-da-comparacao-e2e.md) | Decidido |
| D59 | [Zero itens por filtro da vertical é zero legítimo](0059-zero-por-filtro-e-legitimo.md) | Decidido |
| D60 | [Erro inesperado de pós-processador conta como `partial`](0060-erro-de-posprocessador-e-parcial.md) | Decidido |
| D61 | [`--params` aceita `@arquivo.json`](0061-params-de-arquivo.md) | Decidido |
| D62 | [O comando é `scraper-engine scrape`](0062-nome-do-comando.md) | Decidido |
| D63 | [Estatísticas do CLI em português, com os nomes do `RunResult`](0063-estatisticas-em-portugues.md) | Decidido |
| D64 | [Horário dos logs em UTC com `Z`](0064-logs-em-utc.md) | Decidido |
| D65 | [Blocos `fetch` e `expect` da spec (S5a)](0065-blocos-fetch-e-expect-da-spec.md) | Decidido |
| D66 | [Desfechos com orçamento, disjuntor e regra dos 50%](0066-desfechos-da-s5a.md) | Decidido |
| D67 | [O engine informa `stop_reason`; a plataforma decide o status da verificação](0067-stop-reason-no-engine.md) | Decidido |
| D68 | [`file://` fica fora do espaçamento, disjuntor, orçamento e robots](0068-file-fora-do-guard.md) | Decidido |
| D69 | [Nomes das estatísticas de fetch seguem o DDL](0069-nomes-das-estatisticas-de-fetch.md) | Decidido |
| D70 | [Estado de saúde em memória por processo na S5a](0070-estado-em-memoria-no-cli.md) | Decidido |
| D71 | [Falha ao ler o robots.txt em `strict`](0071-falha-do-robots-txt.md) | Decidido |
| D72 | [Opção `--log-level`; `--max-pages` e `--debug-html` na S5b](0072-opcoes-de-log-e-debug.md) | Decidido |
| D73 | [Fatia S5 dividida em S5a e S5b](0073-s5-dividida-em-s5a-e-s5b.md) | Decidido |
| D74 | [Regras de fetch que os docs não cobriam (S5a)](0074-regras-de-fetch-da-s5a.md) | Decidido |
| D75 | [Nomes complementares das estatísticas de fetch](0075-nomes-complementares-das-estatisticas.md) | Decidido |
| D76 | [Guardas e limites de conteúdo da spec da OLX](0076-guardas-da-spec-da-olx.md) | Decidido |
| D77 | [Parâmetros de busca de imóveis: um objeto validado pela vertical](0077-parametros-de-busca-de-imoveis.md) | Decidido |
| D78 | [Bloco `search` da spec e modelo de parâmetros pelo registro da vertical](0078-bloco-search-da-spec.md) | Decidido |
| D79 | [Só filtros verificados vão para a URL](0079-filtros-verificados-na-url.md) | Decidido (terreno: D92) |
| D80 | [Uma run são várias buscas, cada uma com suas páginas](0080-buscas-de-uma-run.md) | Decidido |
| D81 | [Paginação por parâmetro de página](0081-paginacao.md) | Decidido |
| D82 | [Identidade do item na run e páginas repetidas](0082-identidade-entre-paginas.md) | Decidido |
| D83 | [Conferência de página pedida adiada](0083-conferencia-de-pagina-adiada.md) | Substituído por D90 |
| D84 | [`--debug-html` exige pasta explícita](0084-debug-html.md) | Decidido |
| D85 | [Parâmetros e filtros de imóveis após a S5b](0085-parametros-e-filtros-da-s5b.md) | Decidido (terreno: D92) |
| D86 | [Nomes de avisos e motivos de descarte da S5b](0086-nomes-de-avisos-e-motivos-da-s5b.md) | Decidido |
| D87 | [Exclusão de itens declarada na spec (camada 1)](0087-exclusao-declarada-na-spec.md) | Decidido |
| D88 | [Invariantes de coerência da vertical de imóveis (camada 2)](0088-invariantes-da-vertical.md) | Decidido |
| D89 | [Detector de itens ubíquos, só aviso (camada 3)](0089-detector-de-itens-ubiquos.md) | Decidido |
| D90 | [Conferência da página servida pelo `canonicalUrl`](0090-conferencia-da-pagina-servida.md) | Decidido |
| D91 | [A busca para quando o `pageIndex` devolvido difere do pedido](0091-parada-por-pageindex.md) | Decidido |
| D92 | [Terreno é sempre venda; comércio é aluguel, mas fica de fora](0092-terreno-e-venda.md) | Decidido |
| D93 | [Fixtures dos casos da verificação ao vivo](0093-fixtures-da-verificacao-ao-vivo.md) | Decidido |
| D94 | [Caminho próprio por valor do parâmetro de `expand`](0094-caminho-por-valor-de-expand.md) | Decidido |
| D95 | [Ajustes da S5c que os docs não cobriam](0095-ajustes-da-s5c.md) | Decidido |
| D96 | [`expand_paths`, lista vazia e guardas na carga da spec](0096-expand-paths-na-spec.md) | Decidido |
| D97 | [Mapeamento do desfecho da run para `verificacao.status`](0097-status-da-verificacao.md) | Decidido |
| D98 | [Janela de resultados, novidade e sumiço](0098-janela-e-sumico.md) | Decidido |
| D99 | [Chave de estado da `oferta` e o que se atualiza no lugar](0099-chave-de-estado-da-oferta.md) | Decidido |
| D100 | [Mapeamento do item da vertical para `anuncio` e `oferta`](0100-mapeamento-do-item-para-oferta.md) | Decidido |
| D101 | [API pública de execução do engine e fontes da vertical](0101-api-publica-de-execucao-do-engine.md) | Decidido |
| D102 | [`estatisticas_json` e contadores da verificação com várias fontes](0102-estatisticas-por-fonte.md) | Decidido |
| D103 | [Escopo e infraestrutura da S6](0103-escopo-de-infraestrutura-da-s6.md) | Decidido |
| D104 | [Ajustes do banco da plataforma (S6)](0104-ajustes-do-store-da-s6.md) | Decidido |
| D105 | [Execução do monitoramento e sincronização do catálogo (S6)](0105-execucao-e-catalogo-da-s6.md) | Decidido |
| D106 | [`HealthStore` em SQLite na plataforma (S7)](0106-healthstore-sqlite.md) | Decidido |
| D107 | [Um processo agendador e um laço de eventos](0107-um-processo-agendador.md) | Decidido |
| D108 | [Semântica do agendamento, retenção e comando da plataforma (S7)](0108-agendamento.md) | Decidido |
| D109 | [`conclui_requisicao` no `HealthStore`](0109-conclui-requisicao.md) | Decidido |
| D110 | [Lacunas da implementação da S7](0110-lacunas-da-s7.md) | Decidido |
| D111 | [Processo da API, execução manual e busca avulsa (S8)](0111-processo-da-api.md) | Decidido |
| D112 | [Contrato da API HTTP (S8)](0112-contrato-da-api.md) | Decidido |
| D113 | [Ajustes e lacunas da API (S8)](0113-ajustes-da-api.md) | Decidido |
| D114 | [Ajustes do servidor para o front (S9)](0114-ajustes-do-servidor-para-o-front.md) | Decidido |
| D115 | [Escopo e escolhas do front PWA mínimo (S9)](0115-front-pwa-minimo.md) | Decidido |
| D116 | [Formato das dicas de interface (`x-ui`) no schema da vertical](0116-formato-x-ui.md) | Decidido |
| D117 | [Ajustes e lacunas do front (S9)](0117-ajustes-do-front.md) | Decidido |
| D119 | [Várias cidades, sem cidade de referência, terreno visível](0119-cidades-sem-referencia-e-terreno.md) | Decidido |
| D120 | [A busca é por cidades, de qualquer UF](0120-busca-por-cidades.md) | Decidido |
| D121 | [A busca na OLX é por cidade, na URL](0121-busca-por-cidade-na-url.md) | Decidido |
| D122 | [Autenticação opcional na API local](0122-autenticacao-opcional-local.md) | Decidido |
| D123 | [Filtros de cidade e tipo na lista de ofertas](0123-filtros-de-cidade-e-tipo-nas-ofertas.md) | Decidido |
| D124 | [Notificações push (S10)](0124-notificacoes-push.md) | Decidido |
| D125 | [Empacotamento com Docker (S11)](0125-empacotamento-docker.md) | Decidido |
| D126 | [Token opcional no Docker com porta só local](0126-token-opcional-no-docker.md) | Decidido |
