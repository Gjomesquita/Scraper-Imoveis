# D93: Fixtures dos casos da verificação ao vivo

- Data: 2026-12-10
- Estado: Decidido

## Contexto

As páginas de 2026-12-10 trazem casos que as fixtures atuais não têm: lançamento injetado, terreno, comércio, fallback silencioso e teto de página.

## Decisão

O redutor da D41 (`scripts/reduzir_fixture.py`, D45) passa a aceitar o lote de 2026-12-10 e gera fixtures desses casos. A lista de permissão ganha só o necessário para eles (`property_developer_name` entre as `properties`, `canonicalUrl`, `pageIndex`, `selectedCategoryCode`), com o nome da construtora tratado como texto livre e trocado por marcador. Os ids seguem a troca consistente, continuando a tabela do lote.

## Consequências

O teste de contrato (`tests/test_fixtures_anonimas.py`) continua valendo para todas as fixtures.
