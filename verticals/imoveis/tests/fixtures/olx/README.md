# Fixtures da OLX (reduzidas e anonimizadas)

## Aviso sobre conteúdo de terceiros

O repositório é Apache-2.0, mas o conteúdo destas fixtures (títulos, preços, bairros) é de
anunciantes da OLX. São **dados públicos reduzidos para teste**: sem fotos (as URLs de imagem
apontam para `img.fixture.invalid`), sem identificação de vendedor, sem telefone, e-mail,
documento nem link, e com os ids dos anúncios trocados por números de fixture. A redução reduz o
risco de uso indevido, mas não o elimina. **Os Termos de Uso da OLX não foram verificados** (mesma
ressalva do PRD). Regra completa: `docs/plano/08-proposta-anonimizacao-fixtures.md` (D41).

## Formato

Cada pasta tem `page.html` e `page.meta.json`.

- `page.html` é um HTML mínimo com o payload no formato real da página
  (`self.__next_f.push([1,"..."])`, string JSON escapada), para o teste exercitar o extrator
  `rsc_json` de verdade. O array `ads` fica no objeto de props junto de `pageIndex`,
  `totalOfAds` e `pageSize`.
- `page.meta.json` traz a versão do redutor, o caso, se é sintético, a data da captura, a
  categoria, a página, os parâmetros da busca (só caminho e consulta; nunca cookie, cabeçalho
  ou host), os totais e, nos casos, `ids_do_caso` e `ids_de_contraste` (ids de fixture).
- Todo `listId` é `>= 9000000001`. A mesma troca vale em todas as pastas (um anúncio que
  aparece em duas fixtures tem o mesmo id nas duas).
- Slots de publicidade (sem `listId`) ficam só com `advertisingId` trocado por
  `fixture-slot-<n>` (e `deviceType`); o extrator deve descartá-los.

## Casos

| Pasta | Itens | Slots | O que testa |
| --- | --- | --- | --- |
| `aluguel_pagina_completa` | 50 | 7 | Página 1 de aluguel (`totalOfAds` 358130, `pageSize` 50), com os 7 slots entre os itens |
| `venda_pagina_completa` | 50 | 7 | Página 1 de venda (`totalOfAds` 2564050, `pageSize` 50) |
| `aluguel_sem_tipo_imovel` | 5 | 0 | 1 aluguel sem `real_estate_type` (+4 de contraste) |
| `condominio_zero` | 6 | 0 | `condominio` "R$ 0" (zero legítimo) em 5 itens; 1 de contraste com a propriedade ausente |
| `iptu_ausente` | 6 | 0 | 5 itens sem `iptu` (nulo, não zero); 1 de contraste com "R$ 0" |
| `preco_anterior` | 8 | 0 | `oldPrice` preenchido (4 aluguel, 4 venda) |
| `anuncio_ressuscitado` | 8 | 0 | `lastBumpAgeSecs` > 0 em 6 itens; 2 de contraste com "0" |
| `destaque` | 6 | 0 | `isFeatured` (2) e `hasRealEstateHighlight` (3); 1 de contraste |
| `destaque_fixo_no_topo` | 5 | 0 | **SINTÉTICO** (`sintetico: true`): `fixedOnTop` forçado para `true` em 2 itens, porque nenhum item real tem |
| `finalidade_por_categoria` | 6 | 0 | Títulos que citam venda e aluguel; a finalidade vem só de `listingCategoryId` (3 de 1001, 3 de 1002) |
| `venda_valor_alto` | 5 | 0 | Os 5 maiores valores de venda do lote (até R$ 7.800.000) |
| `slot_sem_listid` | 5 | 2 | Itens com 2 slots sem `listId` no meio |

Nas fixtures de caso, `totalOfAds` é igual ao número de itens e `pageSize` é 50
(`total_de_anuncios_ajustado: true` no meta): os itens vêm de páginas diferentes.

## Como regerar

Exige os HTML brutos locais (`docs/plano/poc1/fixtures` e `docs/plano/poc3/fixtures`, ignorados
pelo git). Na raiz do repositório:

```
uv run python scripts/reduzir_fixture.py regerar
```

A saída é determinística (mesma entrada, mesmos bytes). O comando grava as pastas daqui e a
tabela "id real -> id de fixture" em `../raw/tabela_ids.json`, que o git ignora (`**/fixtures/raw/`)
e **nunca deve ser commitada**. Para reduzir um único HTML:
`uv run python scripts/reduzir_fixture.py reduzir ENTRADA.html --saida PASTA --tabela T.json`.

Quando a OLX mudar o payload: recapture, rode `regerar`, confira o diff e rode
`uv run pytest tests/test_fixtures_anonimas.py`. Esse teste roda no CI e falha se sobrar chave
fora da lista de permissão, telefone, e-mail, CPF/CNPJ, URL fora de `fixture.invalid`, `listId`
fora da faixa, arquivo acima de 120 KB ou `.meta.json` ausente.
