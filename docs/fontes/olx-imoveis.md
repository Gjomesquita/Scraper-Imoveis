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
| URL de busca | `/imoveis/{venda|aluguel}[/{apartamentos|casas}]/estado-{uf}` ou `/imoveis/terrenos/estado-{uf}`, com `?ps=&pe=` em reais (D78, D79, D94) |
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
- **Busca** (D77 a D82, D92, D94): na URL só vão finalidade, tipo (apartamentos e casas sob `/{venda|aluguel}/`; terreno em `/imoveis/terrenos/estado-{uf}`, sempre venda), UF, faixa de preço e página. Quartos, área, vagas, cidade e bairro são filtrados depois da extração. Comércio (1120, aluguel) continua recusado (D92). Sem ordenação. A página servida é conferida pelo `canonicalUrl` (D90) e pelo `pageIndex` (D91); lançamentos injetados são excluídos (D87).

## Histórico de requisições reais

| Data | Rodada | Requisições | Resultado |
| --- | --- | --- | --- |
| 2026-12-03 | PoC-1 (aluguel, SP) | 4 | Todas HTTP 200, espaçadas de 7 a 11 s |
| 2026-12-03 | PoC-3 (venda e aluguel, casas e apartamentos) | 5 | Todas HTTP 200; `/venda/terrenos/` devolveu a venda geral; `sao-paulo-e-regiao` redirecionado para o estado |
| 2026-12-10 | Verificação ao vivo com o motor (`scraper-engine scrape`), autorizada pelo autor | 9 | Todas HTTP 200, sem bloqueio; espera entre requisições de 7,5 a 10,2 s; ver "Verificação de 2026-12-10" |
| 2026-12-12 | Nível cidade na URL (script avulso, sem seguir redirecionamento), autorizada pelo autor (até 7) | 6 | 5 HTTP 200 e 1 HTTP 308, sem bloqueio; espera de 12 a 16 s; ver "Verificação de 2026-12-12" |
| 2026-12-13 | Primeira execução real de um monitoramento (4 cidades de SP e MG, casa e terreno, até R$ 400 mil; busca por cidade da D121), autorizada pelo autor (até 16) | 9 | Todas HTTP 200, sem bloqueio; espera de 12,7 a 16,5 s; 8 de 8 buscas pararam na marca de expansão (uma na página 2); 182 ofertas das 4 cidades, 165 itens de cidades próximas descartados, 47 por tipo conflitante |
| 2026-12-14 | Primeira execução agendada de dentro do contêiner Docker (D125), mesmo monitoramento, autorizada pelo autor | 9 | Todas HTTP 200, sem bloqueio: a imagem Linux (`curl_cffi`, `chrome110`) passa como o Windows; 178 ofertas na base; fecha a pendência da D10 |

Nenhuma outra requisição foi feita além das listadas. Toda nova rodada precisa de autorização expressa do autor e entra nesta tabela.

## Verificação de 2026-12-10

Feita com o motor (`curl_cffi` 0.17.0, `chrome110`, `robots_policy: ignore`), do IP do autor. HTML bruto em `verticals/imoveis/tests/fixtures/raw/live-2026-12-10/` (fora do git).

| # | Requisição | Resultado |
| --- | --- | --- |
| 1 | `/imoveis/aluguel/apartamentos/estado-sp` | 200, 1,0 MB, 852 ms; 57 brutos, 50 itens, 7 slots; `totalOfAds` 256.289 |
| 2–3 | mesma busca com `?ps=1500&pe=4000` e `&o=2` (params, `--max-pages 2`) | 200 e 200; `pe` é **inclusivo** (4 itens a R$ 4.000); página 2 com `pageIndex` 2; 7 repetidos entre as páginas (ver abaixo) |
| 4 | `/imoveis/venda/casas/estado-rj` | 200; categoria 1001; `estado-rj` funciona |
| 5 | `/imoveis/terrenos/estado-sp` (R3) | 200; `selectedCategoryCode` 1100; `real_estate_type` = `Terrenos`; propriedades `size`, `condominio`, `iptu`; finalidade nula pela D32 (preços nulos) |
| 6 | `/imoveis/comercio-e-industria/estado-sp` (R4) | 200; categoria 1120; 43 de 50 itens **sem** `real_estate_type`; propriedades `size`, `iptu`, `condominio`, `garage_spaces` |
| 7 | `/imoveis/aluguel/estado-sp?o=101` (R5) | 200 com `pageIndex` **100**: a OLX limita à página 100 em silêncio |
| 8 | `/imoveis/aluguel/estado-sp?ps=25000&pe=26000` (R6) | 200; `totalOfAds` 4.038 (menos de 5.000); última página real não verificada |
| 9 | `.../outras-cidades/cidade-inexistente-xyz` (R7) | 200 com `canonicalUrl` `/imoveis/aluguel` e 581.602 anúncios: **fallback silencioso para o Brasil inteiro** |

**Calibração:** páginas de 785 KB a 1,03 MB (o `min_bytes` de 200 KB fica abaixo de 26% da menor); latência de 496 a 1.100 ms (o `slow_after_s` de 8 s fica 7 vezes acima); pelo menos 42 itens por página (o `min_items` de 20 se mantém).

**Achado: 7 anúncios de lançamento injetados em toda página.** Os mesmos 7 `listId` (construtoras, com a propriedade `property_developer_name`) aparecem nas posições 6, 13, 20, 27, 34, 41 e 48 de todas as listagens, de qualquer categoria e UF. Eles trazem o `listingCategoryId` **da página** (1002 numa busca de aluguel), `real_estate_type` "Venda - apartamento padrão" e preço de venda ("A partir de R$ 289.880"). Pela D32 viram **aluguel de R$ 289.880 por mês**. São também a causa dos "repetidos entre páginas", e não a janela deslizante.

## Verificação de 2026-12-12

Script avulso (`curl_cffi`, `chrome110`, `allow_redirects=False`), do IP do autor, espera de 12 a 16 s. HTML bruto em `verticals/imoveis/tests/fixtures/raw/live-2026-12-12-cidade/` (fora do git). Plano: estudo feito sem requisição a partir das fixtures e de buscadores; a 7ª requisição (formato antigo com região) era condicional e não foi necessária.

| # | Requisição | Resultado |
| --- | --- | --- |
| 1 | `/imoveis/venda/casas/estado-sp/guarulhos` (link do rodapé) | 200; canônico igual ao pedido; `filters.loc_municipality_id` 3518800 (código IBGE); `totalOfAds` 17.468; 50 de 50 itens de Guarulhos |
| 2 | `/imoveis/venda/casas/estado-sp/sao-bento-do-sapucai` | 200; canônico igual; município 3548609; `totalOfAds` 105; 50 de 50 de São Bento do Sapucaí |
| 3 | `/imoveis/terrenos/estado-sp/santo-antonio-do-pinhal?pe=400000` | 200; município 3548203; `filters.price.max` 400000; **`expansionLoc`** ("Expandimos a região da sua busca", `index` 37); 37 itens da cidade e depois 13 de cidades próximas; `totalOfAds` 107.925 (o conjunto expandido) |
| 4 | `/imoveis/venda/casas/estado-mg/paraisopolis` | 200; município 3147303; **`expansionLoc`** com `index` 22; 22 itens da cidade e 28 de cidades próximas; `totalOfAds` 97.390 |
| 5 | `/imoveis/terrenos/estado-mg/sapucai-mirim` | 200; município 3165404; `totalOfAds` 182; 50 de 50 de Sapucaí-Mirim |
| 6 | `/imoveis/venda/casas/estado-sp/cidade-inexistente-xyz` | **308** para `/imoveis/venda/casas` (Brasil inteiro) |

**Achados:**

- O nível cidade é respeitado no formato `/{categoria}/estado-{uf}/{slug}`, com o slug = nome do município sem acento, em minúsculas e com hífen (o mesmo formato do rodapé desde 10/12). A OLX identifica a cidade pelo código IBGE (`loc_municipality_id`), presente em `filters`, `topazioQuery`, `locations` e no último breadcrumb.
- Cidade com poucos anúncios: a OLX completa a página com cidades próximas e marca com `expansionLoc.index` a posição onde a expansão começa (os itens antes dele são da cidade). O `totalOfAds` passa a ser o do conjunto expandido.
- Slug desconhecido: 308 para a categoria no Brasil inteiro (sem estado), diferente do 200 silencioso do formato antigo (R7 de 10/12).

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
