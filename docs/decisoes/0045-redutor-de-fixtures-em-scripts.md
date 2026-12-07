# D45: o redutor de fixtures fica em `scripts/`

- Data: 2026-12-07
- Estado: Decidido

## Contexto

A D41 previa `tools/reduzir_fixture.py`, mas a S1 já criou `scripts/` para ferramentas do repositório.

## Decisão

A ferramenta é `scripts/reduzir_fixture.py`. Não existe pasta `tools/`.

## Consequências

Uma pasta só para scripts. O teste de contrato (`tests/test_fixtures_anonimas.py`) importa o redutor por `pythonpath = ["scripts"]`.
