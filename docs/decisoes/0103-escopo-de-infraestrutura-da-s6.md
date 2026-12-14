# D103: Escopo e infraestrutura da S6

- Data: 2026-12-11
- Estado: Decidido

## Contexto

A S6 deixou em aberto o dono do `HealthStore`, os campos de `parametros_json` e `opcoes_json`, o ciclo de vida da `verificacao`, a retenção e a infraestrutura do SQLite.

## Decisão

1. **`HealthStore` em SQLite é da S7.** A S6 só grava `requisicao_log` e o resumo de `fonte_saude` ao fim da run (D70).
2. **`parametros_json`** guarda o objeto validado (`exclude_none`, D77). **`opcoes_json`** tem `queda_min_cent` (padrão 100) e `sumico_apos` (padrão 3), validado por modelo.
3. **`verificacao`** nasce no início da execução e `finalizada_em` fica nulo até terminar. `pulada` não afeta o `baseline`.
4. **Retenção** (365 dias de anúncios sem favorito, 90 de eventos vistos, 30 de `requisicao_log`) entra como funções, sem agendar.
5. **SQLite:** API síncrona (S7 e S8 usam `asyncio.to_thread`); recusa SQLite abaixo de 3.37; WAL, `foreign_keys`, `busy_timeout`; `VACUUM INTO` antes de migrar; runner de migrações com `schema_version` criada só pelo runner.
6. **Migração:** a cópia que vale para o banco é `platform/src/scraper_platform/migrations/0001_inicial.sql`; `docs/plano/ddl-v2/migrations/0001_inicial.sql` fica como origem histórica, com nota. O `CLAUDE.md` passa a apontar para a cópia do pacote.

## Consequências

Complementa D12, D15, D37, D38 e D70.

> **Nota (2026-12-11):** o item 1 foi superado na S7: `requisicao_log` é gravado pelo `HealthStore` da plataforma a cada requisição (D109), e o fim da run só grava `ultimo_tipo`, `ultimo_ok_em` e `ultima_falha_em` (D106 item 6).
