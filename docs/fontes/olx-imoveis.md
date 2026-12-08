# Fonte: OLX Imóveis

Registro por fonte previsto no plano de bootstrap (`docs/plano/05-estudo-portar-e-monorepo.md`, fatia 5 e issue 37). Resume o que vale hoje para a OLX; a evidência fica nos documentos citados.

## Identificação

| Item | Valor |
| --- | --- |
| Spec | `verticals/imoveis/src/scraper_imoveis/sources/olx-imoveis.yaml` |
| Vertical | `imoveis` (`verticals/imoveis/src/scraper_imoveis/vertical.yaml`) |
| `base_url` | `https://www.olx.com.br/imoveis` |
| Extrator | `rsc_json` sobre `self.__next_f.push` (array `ads`; total em `totalOfAds`, página em `pageSize`) |
| Última verificação ao vivo (`last_verified`) | 2026-12-03 (PoC-1 e PoC-3) |
| Parâmetros de busca | `ParamsImoveis` (`verticals/imoveis/src/scraper_imoveis/params.py`, D77) |
| URL de busca | `/imoveis/{venda|aluguel}[/{apartamentos|casas}]/estado-{uf}?ps=&pe=`, preço em reais (D78, D79) |
| Paginação | `o=n` a partir da página 2; `max_pages` 3 por padrão (D81) |
| Identidade | `codigo_na_fonte` (`listId`), deduplicada na run (D82) |

## Decisões que valem para esta fonte

- **robots.txt: `ignore`** (D17). Decisão consciente do autor: uso pessoal e local, requisições saindo da máquina dele. O robots.txt da OLX bloqueia os parâmetros de busca `o=`, `ps=`/`pe=`, `rs=`/`re=` e `sf=`. A escolha é registrada no log a cada execução (M14). Os Termos de Uso da OLX **não foram verificados**.
- **Caso a caso só para o robots.txt** (D24). Frequência e taxa seguem o espaçamento e o disjuntor (D35), ajustáveis em `fetch.*` na spec (D65).
- **Cliente HTTP:** `curl_cffi` 0.17.0 com perfil `chrome110` (D73). As PoCs passaram com `chrome` e `chrome110`; o `impit` (Node) tinha dado 403.
- **Finalidade** pelo `listingCategoryId`: 1001 venda, 1002 aluguel (D32). Venda e aluguel no mesmo anúncio são dois anúncios.
- **Dados só dos campos estruturados**; o título nunca é fonte de preço ou atributo (D18).
- **Localização:** o payload só conhece o estado; cidade e bairro são filtrados depois da extração (D20, D50).
- **Fixtures** reduzidas e anonimizadas (D41), geradas por `scripts/reduzir_fixture.py` (D45).
- **Busca** (D77 a D82): na URL só vão finalidade, tipo (apartamentos e casas), UF, faixa de preço e página. Quartos, área, vagas, cidade e bairro são filtrados depois da extração. Terreno e comercial são recusados até a rodada R3/R4. Sem ordenação. A conferência da página servida está adiada (D83).

## Histórico de requisições reais

| Data | Rodada | Requisições | Resultado |
| --- | --- | --- | --- |
| 2026-12-03 | PoC-1 (aluguel, SP) | 4 | Todas HTTP 200, espaçadas de 7 a 11 s |
| 2026-12-03 | PoC-3 (venda e aluguel, casas e apartamentos) | 5 | Todas HTTP 200; `/venda/terrenos/` devolveu a venda geral; `sao-paulo-e-regiao` redirecionado para o estado |

Nenhuma outra requisição foi feita desde então. Toda nova rodada precisa de autorização expressa do autor e entra nesta tabela.

## Pendências que só uma requisição real resolve

Do estudo S1 (`docs/plano/02-estudo-olx-localizacao-e-categorias.md`, R1 a R7): nível cidade e região, payload de terrenos (1100) e de comércio (1120), teto de paginação (`o=101`), fim da lista em resultado pequeno, falha silenciosa para slug inventado. Do estudo S2: latência (base de `slow_after_s`) e tamanho da página de desafio (base de `min_bytes`).

Da S5b: o caminho `estado-{uf}` nas UFs além de SP, RJ, PR, BA, CE e SC; `apartamentos`/`casas` combinados com `ps`/`pe` e com `o`; se `pe` é inclusivo; o tamanho real das páginas para calibrar `min_bytes` e `min_items`.

Sem requisição automatizada, o autor pode copiar do navegador: a URL com bairro selecionado e a URL com ordenação "Mais recentes".

## Como atualizar a fonte quando ela quebrar

1. Confirmar a quebra pelas estatísticas do `scraper-engine scrape` (`outcome`, `erros`, `erros_normalizacao`, `erros_schema`), não pela lista vazia.
2. Com autorização, capturar uma página nova e guardar o HTML bruto fora do git (`docs/plano/poc*/fixtures/` ou `**/fixtures/raw/`).
3. Ajustar o YAML da spec (os comentários explicam cada campo).
4. Regerar as fixtures reduzidas (`uv run python scripts/reduzir_fixture.py regerar`) e os goldens (`UPDATE_GOLDEN=1 uv run pytest verticals/imoveis/tests`), revisando o diff.
5. Atualizar `last_verified` na spec e a tabela de histórico acima.
