# Scraper-Imoveis (workspace `scraper-searcher`)

Motor de scraping declarativo e agnóstico, mais um produto de busca e monitoramento de imóveis (aluguel e compra, Brasil), com a OLX Imóveis como primeira fonte. Uso pessoal, open source (Apache-2.0). Converse em português.

## Fontes de verdade (em ordem de precedência)

1. `docs/decisoes/` — decisões a partir da D42 (`NNNN-titulo.md`) e o protocolo em `README.md`.
2. `docs/plano/00-decisoes.md` — registro histórico D1 a D41. Vale mais que o PRD quando divergirem.
3. Modelo de dados: `platform/src/scraper_platform/migrations/0001_inicial.sql` (a migração do pacote é a fonte de verdade, D103; `docs/plano/ddl-v2/migrations/` é a origem histórica), `docs/plano/07-dicionario-de-dados.md` e `docs/plano/06-ddl-tipado-d37.md`. O `gerar_ddl.py` está desatualizado: não use.
4. Estudos: `docs/plano/02` a `05` (S1 a S4). O `05` traz o plano de bootstrap em fatias S0 a S11 e as 38 issues.
5. Fixtures: `docs/plano/08-proposta-anonimizacao-fixtures.md` (D41).
6. `docs/plano/prd.md` — cópia local, pode estar defasada.

## Estrutura

Monorepo uv: `engine/` (`scraper_engine`), `platform/` (`scraper_platform`), `verticals/imoveis/` (`scraper_imoveis`), `web/` (React 18 + Vite + Mantine 8, npm). Regra de dependência verificada por `scripts/check_architecture.py`: o engine não conhece imóveis, OLX, a plataforma nem verticais. Comandos de qualidade em `CONTRIBUTING.md` e `.github/workflows/ci.yml`.

## Regras de trabalho

- **Quem decide é o autor.** Decisão nova vira arquivo em `docs/decisoes/` (Contexto, Decisão, Consequências) e entra no índice do `README.md`; decisão substituída não se apaga. Proponha e espere aprovação antes de decidir rumo.
- **Nada sai da máquina sem pedido explícito:** sem push, sem PR, sem requisições reais à OLX (testes `live` só com autorização). Commits locais são permitidos.
- **Antes de cada fatia:** resuma o que entendeu e proponha o plano; espere aprovação. Cada fatia em branch própria, criada a partir da anterior.
- **Dados brutos das fixtures ficam fora do git** (`docs/plano/poc*/fixtures/`, `**/fixtures/raw/`).

## Delegação a subagentes

Delegue quando o trabalho for paralelizável (um subagente por bloco independente, sem arquivos em comum).

**Antes de delegar, confira se os docs que o pedido vai citar estão fechados:**

- coerentes entre si (decisões, dicionário, migração, estudos);
- coerentes com o código atual (nomes, formatos e contratos já implementados);
- sem decisão nova que ainda não chegou a eles (por exemplo, uma D5x que altera algo do dicionário ou do PRD).

Se achar divergência, doc desatualizado ou lacuna que afete a tarefa, **pare e avise o autor antes de delegar**. Diga qual é o doc, qual é a divergência e o que proponho (atualizar o doc ou registrar uma decisão). Só delegue depois da resposta. Não corrija o doc por conta própria nem deixe o subagente escolher entre versões.

O pedido ao subagente **aponta para os docs, não dita a solução**. Ele traz:

1. **Objetivo** — o resultado e por que ele importa.
2. **Fontes de verdade** — caminhos em `docs/` (e código existente) em ordem de precedência, dizendo qual vale em caso de conflito e quais estão desatualizados.
3. **Escopo** — pastas que pode tocar e as que não pode.
4. **Contratos fixos** — só quando dois blocos paralelos dependem de uma interface que ainda não existe em doc; nesse caso, registre o contrato em decisão depois.
5. **Critério de pronto** — comandos de validação e o que precisa passar.
6. **Relatório** — o que mudou, a justificativa de cada escolha com referência ao doc, e as **pendências**.

Não repita no pedido listas de nomes, valores ou regras que os docs já definem. Onde os docs não respondem, o subagente escolhe o mínimo e devolve a lacuna como pendência; nunca decide no lugar do autor. Ao receber o relatório, confira o resultado (diff, testes em clone limpo) antes de relatar ao autor.
