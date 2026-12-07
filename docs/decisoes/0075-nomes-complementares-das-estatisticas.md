# D75: Nomes complementares das estatísticas de fetch

- Data: 2026-12-07
- Estado: Decidido

## Contexto

A D69 fixou os nomes por requisição e do disjuntor; a implementação da S5a precisou de outros grupos.

## Decisão

Além dos campos da D63 e da D69, o objeto de estatísticas tem: `stop_reason`, `robots_policy`, `estado_saude` (`memoria_do_processo`, D70), `avisos` (contagem por nome), `falhas_por_tipo` (requisições sem `ok`, por `tipo`, contando retentativas), `requisicoes` (cada uma também com `url`), `disjuntor`, `espacamento` (multiplicador por domínio) e `orcamento` (`requisicoes_run`, `max_requests_per_run`, `requisicoes_hora` por domínio, `max_requests_per_hour`). Cada página em `paginas` tem também `tipo`.

## Consequências

Complementa a D69; é o contrato com `verificacao.estatisticas_json` (S6).
