# D101: API pública de execução do engine e fontes da vertical

- Data: 2026-12-11
- Estado: Decidido

## Contexto

A plataforma só tem a API pública do engine para executar uma busca, mas a montagem do `Pipeline` e do objeto de estatísticas (D63, D69, D75) está em funções privadas do `cli.py`. O `VerticalRegistrada` (D55) não diz onde estão as specs das fontes da vertical nem o nome dela.

## Decisão

1. O engine expõe uma função pública de execução de busca (spec, fonte, parâmetros, fetcher e relógio opcionais, `max_pages`) que devolve o `RunResult`, e `RunResult.estatisticas()` com o objeto da D63/D69/D75; o CLI passa a usar as mesmas peças.
2. `VerticalRegistrada` ganha `nome` e `fontes` (caminhos relativos das specs dentro de uma pasta de specs da vertical, e a pasta). Para imóveis: nome `Imóveis` e a spec da OLX.
3. O catálogo (`vertical`, `fonte`, `dominio`, `tipo_imovel`) é sincronizado pela plataforma a partir dessas informações: `spec_hash` e `schema_hash` são SHA-256 dos arquivos, o host vem da `base_url`, `spec_verificada_em` vem de `last_verified`.
4. Fonte com `ativa = 0` não entra na execução.

## Consequências

Mudança no engine dentro da S6. Complementa D55 e D78.
