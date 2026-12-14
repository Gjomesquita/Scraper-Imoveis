# D104: Ajustes do banco da plataforma (S6)

- Data: 2026-12-11
- Estado: Decidido

## Contexto

A implementação de D97 a D103 no banco da plataforma deixou casos sem regra explícita.

## Decisão

1. `estatisticas_json` ganha, além do formato da D102, `cobertura_completa` (por fonte), `itens_por_fonte` e `hashes` (`spec_hash:schema_hash` por fonte), que o sumiço por consulta usa.
2. Status com várias fontes: `ok` com `pulada` vira `parcial`; `ok` com `falha` vira `falha`, e os itens da fonte boa são gravados.
3. `ok_empty_filtered` **nunca** conta como ausência para o sumiço (estende o item 2 da D98).
4. Só a exclusão `encerrado` gera `reaparecido`; anúncio sumido e não excluído que volta não gera evento (S3, 2.3).
5. O `novo` com `renovado_ha_s > 0` é gravado e não é notificado (`listar_eventos_para_notificar` o filtra).
6. `OpcoesMonitoramento` é validada por dataclass, sem Pydantic na plataforma.
7. O registro da vertical de imóveis (`nome`, `pasta_specs`, `fontes`) ganha teste próprio.
8. `executar_fonte` aceita `relogio` e `rng` opcionais, repassados ao `Guard`.

## Consequências

Complementa D98, D101, D102 e D103.
