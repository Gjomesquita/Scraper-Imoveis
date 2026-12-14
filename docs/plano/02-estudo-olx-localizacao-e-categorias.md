# Estudo S1: como a OLX codifica localização e categorias

> **Nota (2026-12-13, D121):** desde 2026-12-10 o rodapé publica cidades no formato `estado-{uf}/{cidade}`, sem região, e a verificação de 2026-12-12 (`docs/fontes/olx-imoveis.md`) confirmou que o nível cidade é respeitado. As seções 1.2 a 1.6 descrevem o estado anterior.

Data: 2026-12-04. Escopo: somente as páginas já salvas (`poc1/fixtures/*.html` e `poc3/fixtures/*.html`, 9 páginas, 450 itens `ads` com `listId`, 310 anúncios únicos). **Nenhuma requisição nova foi feita.** Marcação: **[V]** verificado nos arquivos (arquivo e trecho citados); **[NV]** não verificado (hipótese ou lacuna).

Método: decodifiquei o payload `self.__next_f.push` de cada fixture e li as chaves com `value_after` (`s1/jx.py`). Os scripts de análise ficaram no scratchpad (`...\scratchpad\s1\`: `dec.py`, `an*.py`); nada foi gravado nos arquivos existentes. Abreviações: A, B, C, D = `poc1/fixtures/{A_path_chrome, B_path_chrome110, C_query_precos, D_query_pagina2}.html`; VG, VA, VC, VT, AA = `poc3/fixtures/{venda_geral, venda_apartamentos, venda_casas, venda_terrenos, aluguel_apartamentos}.html`.

## Resumo das respostas

1. A listagem **não expõe filtro de cidade nem de bairro**. O payload só conhece o estado (`loc_state_id`). A única fonte de URLs de cidade é o **rodapé SEO** (75 links fixos, cidades grandes). O slug de região/cidade **não é derivável por regra**; o de bairro **não aparece em nenhuma fixture**.
2. Terrenos é uma **categoria irmã** (`1100`, `/imoveis/terrenos/estado-sp`), não um subtipo de venda. `/imoveis/venda/terrenos/...` tem um segmento desconhecido, que a OLX ignora e serve a venda geral (`1001`). Comércio é `1120` (`/imoveis/comercio-e-industria`), lançamentos `1140` (`/imoveis/lancamentos`), temporada `1080` (`/imoveis/temporada`).
3. Os 3 ids repetidos não vêm de destaque. Reproduzi **2** (não 3), e são a cauda da página 1 e a cabeça da página 2, sem nenhuma marca: efeito de janela deslizante. Destaque e patrocínio existem e são identificáveis: `lastBumpAgeSecs > 0` marca 92 de 92 itens "ressuscitados".
4. Anúncio "venda ou aluguel" é, no payload, **dois anúncios separados** (dois `listId`, categorias `1001` e `1002`), cada um com um único preço. D19 não muda.
5. Há `totalOfAds`, `pageSize` e `pageIndex`; **não há "total de páginas"**. O paginador do HTML aponta a "Última página" sempre para `o=100`, mesmo com 358 mil resultados: teto provável de 100 páginas (5.000 itens por consulta).
6. Vale entrar na vertical: `oldPrice`, `lastBumpAgeSecs` (como marcador de reaparecido), `hasRealEstateHighlight`/`isFeatured`, nome do anunciante, `imageCount`, `re_features` e `re_complex_features`, `url` com a região, `ddd`. Não existem coordenadas.

---

## 1. Onde a OLX expõe localização, e o formato dos slugs

### 1.1 O que há no payload da listagem [V]

Em todas as 9 fixtures a localização estruturada se resume a:

```
"filters":{"pageIndex":1,"selectedCategoryCode":"1002","sort":"relevance","loc_state_id":"35"}
"locations":[{"id":"loc_state_id-35","title":"São Paulo","subtitle":"São Paulo","label":"São Paulo","path":"/estado-sp","uf":"SP","legacyStateId":"1","filters":{"loc_state_id":"35"}}]
"breadcrumbs":[{"id":"national-1","label":"Brasil","path":"/imoveis/aluguel"},{"id":"loc_state_id-35","label":"São Paulo","path":"/imoveis/aluguel/estado-sp"}]
"searchLinks":[{"label":"Início","url":"https://www.olx.com.br/"},{"label":"Imóveis","url":"/imoveis/estado-sp"}]
"topazioQuery":"app=listing-desktop&lim=50&group_and_count=company_ad,search_category&search_category=1002&sort=relevance&loc_state_id=35&o=1"
```

(`A_path_chrome.html`, payload; `locationPickerDisabled:false` ao lado de `locations`.)

- O único parâmetro de localização que aparece em todo o payload é `loc_state_id` (`grep` por `loc_` nas 9 fixtures devolve só `loc_state_id`). Os ids têm o formato `<tipo>-<id>` (`loc_state_id-35`); que exista `loc_city_id` ou similar é **[NV]**.
- `breadcrumbs` tem dois níveis: `national-1` (Brasil) e o estado. Nada de região, cidade ou bairro.
- O `filtersTemplate` (`filters_1002_v6`, `filters_1001_v6`) **não tem filtro de localização**: são `search_category`, `realestatetype_*`, `re_types`, `price`, `iptu`, `rooms`, `bathrooms`, `garage_spaces`, `size`, `re_features`, `re_complex_features`, `company_ad`, `sort` e dois toggles do "Festival da Mudança". A localização é um componente separado (o seletor, `$L37`), cujos dados vêm de fora do payload da listagem: **[NV]**.
- A `categoriesList` e o `datasource` de `search_category` apontam para `https://www.olx.com.br/api/filters/v1/categories`. Não há endpoint de localidades nas fixtures.

### 1.2 Os links de cidade existem só no rodapé SEO [V]

No HTML (não no payload RSC) há 75 links `olx-seo-footer__link`, **idênticos em todas as páginas** (A e VT têm os mesmos 10 prefixos `estado-XX/...`). São uma lista editorial de cidades grandes, não um índice de localidades. Exemplos, copiados de `A_path_chrome.html`:

| Nível observado | Caminho (depois de `/imoveis/{finalidade}/{tipo}/`) |
| --- | --- |
| Só macro-região | `estado-sp/sao-paulo-e-regiao` · `estado-pr/regiao-de-curitiba-e-paranagua` · `estado-sp/grande-campinas` |
| Macro-região + cidade | `estado-rj/rio-de-janeiro-e-regiao/niteroi` · `estado-ba/grande-salvador/salvador` · `estado-ce/fortaleza-e-regiao/fortaleza` |
| Macro + sub-região + cidade | `estado-sp/sao-paulo-e-regiao/outras-cidades/guarulhos` · `estado-sp/sao-paulo-e-regiao/abcd/santo-andre` · `estado-sp/grande-campinas/regiao-de-campinas/campinas` · `estado-sc/norte-de-santa-catarina/regiao-de-joinville-e-norte-do-estado/joinville` |
| Sub-região repetida | `estado-pr/regiao-de-londrina/regiao-de-londrina/londrina` · `estado-ba/grande-salvador/grande-salvador/camacari` · `estado-sp/regiao-de-ribeirao-preto/regiao-de-ribeirao-preto/ribeirao-preto` |

Também há links **malformados** no rodapé da própria OLX (`/imoveis/imoveis/aluguel/...rio-de-janeiro-e-regiao`, `/imoveis/https://www.olx.com.br/imoveis/aluguel/...sao-jose-dos-campos`), e rótulos trocados (o link "Alugar imóvel em São Paulo" aponta para `venda/casas`). O rodapé é fonte de **exemplos**, não de dados confiáveis.

### 1.3 Formato dos slugs

- **Estado:** `estado-{uf}` em minúsculas [V] (`estado-sp`, `estado-rj`, ...).
- **Cidade:** minúsculas, sem acento, hifenizado [V]: `sao-jose-dos-campos`, `balneario-camboriu`, `sao-caetano-do-sul`, `mogi-das-cruzes` (este último não visto como link). Parece o slug do nome do município, mas a equivalência `slug(locationDetails.municipality) == slug da URL` só foi conferida por inspeção nos exemplos acima: **[NV]** como regra geral.
- **Macro-região e sub-região:** nomes editoriais **sem regra** [V]: `sao-paulo-e-regiao`, `grande-campinas`, `regiao-de-ribeirao-preto`, `baixada-santista-e-litoral-sul`, `vale-do-paraiba-e-litoral-norte`, `regioes-de-porto-alegre-torres-e-santa-cruz-do-sul` (plural), `outras-cidades`, `abcd`. A profundidade varia de 1 a 3 níveis depois do estado. **Não dá para montar o caminho de uma cidade só a partir do nome**: é preciso saber a macro-região e, às vezes, a sub-região.
- **Bairro:** **nenhuma fixture tem link, slug ou filtro de bairro** [V por ausência]. Só existe o bairro como texto no anúncio (`locationDetails.neighbourhood`, `location` = "Cidade, Bairro"). O formato do slug de bairro é **[NV]**.
- **DDD:** não há caminho com DDD (`grep` por `ddd-N` não encontra nada) [V]. O DDD só aparece como campo do anúncio (`locationDetails.ddd`).

### 1.4 O que cada anúncio entrega (isto é o que permite o filtro pós-extração, D20)

`locationDetails` está presente nos 310 anúncios únicos, sempre com as quatro chaves preenchidas (nenhum sem município ou bairro) [V]:

```
"location":"Santos, Boqueirão"
"locationDetails":{"municipality":"Santos","ddd":"13","neighbourhood":"Boqueirão","uf":"SP"}
"url":"https://sp.olx.com.br/baixada-santista-e-litoral-sul/imoveis/apartamento-com-2-dormitorios-...-1558336585"
```

A `url` do anúncio tem o formato `https://{uf}.olx.com.br/{macro-região}/imoveis/{slug}-{listId}` [V, 310 de 310 no padrão]. Isso dá a **macro-região de graça**, por anúncio. Mapeamento observado (só SP, 310 anúncios): macro `sao-paulo-e-regiao` → DDD 11 (13 municípios, inclui Itu e Mogi das Cruzes); `baixada-santista-e-litoral-sul` → 13; `grande-campinas` → 19; `vale-do-paraiba-e-litoral-norte` → 12; `regiao-de-sorocaba` → 15; `regiao-de-presidente-prudente` → 18 (e traz Araçatuba, então DDD e macro-região não são 1:1 em todo o Brasil: **[NV]**).

### 1.5 A região é descartada em silêncio [V]

Na PoC-3 as 5 URLs pediam `.../estado-sp/sao-paulo-e-regiao` e todas terminaram em `.../estado-sp` (`poc3/fixtures/report.json`, campo `final_url`: `https://www.olx.com.br/imoveis/venda/estado-sp`). O mesmo vale para a PoC-1: A, B, C e D foram pedidas com `/sao-paulo-e-regiao`, mas o payload traz só `loc_state_id=35` e o canonical é `.../aluguel/estado-sp` (`canonicalUrl` em A e D; `final_url` não foi registrado na PoC-1, então o redirecionamento HTTP em si é **[NV]** para A a D). Ponto curioso: a URL de região **é a que o rodapé da própria OLX publica** (`.../apartamentos/estado-sp/sao-paulo-e-regiao`). Por que a OLX redireciona o que ela mesma linka (cookie de localização? comportamento do `curl_cffi` sem sessão? mudança de produto?) é **[NV]**.

### 1.6 Dá para montar a URL de uma cidade ou bairro?

- **Cidade:** parcialmente. OLX publica URLs de cidade (rodapé), então o padrão `.../estado-{uf}/{macro}[/{sub}]/{cidade}` existe. Mas (a) nenhuma foi requisitada, então **não sei se o nível cidade também é descartado como o nível região** [NV]; (b) macro e sub-região precisam ser consultadas, não calculadas.
- **Bairro:** não há evidência alguma. **[NV]**.
- **Enquanto isso:** o filtro por cidade/bairro pós-extração (D20) é viável e sem perda de campos, porque os 310 anúncios trazem `municipality` e `neighbourhood`. O custo é ler páginas que o filtro depois descarta, e o teto de 100 páginas (item 5) limita o alcance.

---

## 2. Rotas de categorias

### 2.1 A lista de categorias da própria página [V]

`categoriesList` (em A, e igual em VG, VT, VA), filhos de `Imóveis` (`1000`):

| Código | Rótulo | `friendlyPath` | `href` (estado SP) |
| --- | --- | --- | --- |
| 1001 | Venda - casas e apartamentos | `imoveis/venda` | `/imoveis/venda/estado-sp` |
| 1002 | Aluguel - casas e apartamentos | `imoveis/aluguel` | `/imoveis/aluguel/estado-sp` |
| 1080 | Temporada | `imoveis/temporada` | `/imoveis/temporada/estado-sp` |
| 1100 | Terrenos, sítios e fazendas | `imoveis/terrenos` | `/imoveis/terrenos/estado-sp` |
| 1120 | Comércio e indústria | `imoveis/comercio-e-industria` | `/imoveis/comercio-e-industria/estado-sp` |
| 1140 | Imóvel Novo | `imoveis/lancamentos` | `/imoveis/lancamentos/estado-sp` |

Trecho: `{"name":"1100","label":"Terrenos, sítios e fazendas","value":"1100","parentId":"1000","extraData":{"friendlyPath":"imoveis/terrenos"},"href":"https://www.olx.com.br/imoveis/terrenos/estado-sp"}`.

**Venda e aluguel (1001, 1002) são categorias; terrenos, comércio, temporada e lançamentos são categorias irmãs.** Nenhuma das quatro tem a divisão venda/aluguel na URL. Se terreno ou sala comercial para alugar existem como itens de `1100`/`1120`: **[NV]**.

### 2.2 Subtipos (só dentro de 1001 e 1002) [V]

O filtro `realestatetype_1001` / `realestatetype_1002` (query string `ret`) tem:

- Venda (1001): `1020` Apartamentos (`friendlyPath: apartamentos`), `1040` Casas (`casas`). **Só esses dois.**
- Aluguel (1002): `1020` apartamentos, `1040` casas, `1060` Quartos para alugar (`aluguel-de-quartos`).
- `re_types` (query `rts`), 7 subtipos: `300` Casa de condomínio (`casas-de-condominio`), `301` Casa de vila, `302` Cobertura, `303` Duplex ou triplex, `304` Kitnet, `305` Loft, `306` Padrão; só alguns têm `friendlyPath`.

`topazioQuery` confirma o mapeamento: em VA, `search_category=1001&category=1020`; em VC, `category=1040`; em AA, `search_category=1002&category=1020`.

### 2.3 Por que `/venda/terrenos/` devolveu a venda geral [V]

Em `venda_terrenos.html`:

```
"listingUrl":"/imoveis/venda/terrenos/estado-sp"        <- eco da URL pedida
"selectedCategory":{"value":"1001","name":"Venda - casas e apartamentos",...}
"filters":{"pageIndex":1,"selectedCategoryCode":"1001","sort":"relevance","loc_state_id":"35"}   <- sem realestatetype
"canonicalUrl":"https://www.olx.com.br/imoveis/venda/estado-sp"
"pageTitle":"Imóveis à venda SP", "totalOfAds":2564050
```

O segmento `terrenos` **não é uma opção do filtro de tipo de venda** (só `apartamentos` e `casas`). A OLX não deu 404: ignorou o segmento desconhecido e serviu `1001` sem subtipo. O resultado é idêntico a `venda_geral.html`: mesmos 50 `listId`, **mesma ordem**, mesmo `totalOfAds` (2.564.050). A rota correta é a categoria irmã: `/imoveis/terrenos/estado-sp` (código `1100`).

Lição de engenharia: **a OLX falha em silêncio**. O motor precisa validar a resposta contra o pedido (ver 7.3), caso contrário um slug errado vira "novidades" de outra categoria. O mesmo mecanismo explica a região descartada (1.5).

### 2.4 O que continua sem verificação [NV]

O payload de `1100`, `1120`, `1140` e `1080`: `real_estate_type` (hoje começa com "Venda - " ou "Aluguel - "), se `properties` traz `size`, `condominio` etc., se o `filtersTemplate` muda (`filters_1100_v6`?), se existem subcategorias (comércio: salas, galpões?), e como a finalidade é derivada nessas categorias. Só as próprias páginas dizem; ver a lista de requisições mínimas (seção 8).

---

## 3. Destaque, patrocínio e os ids repetidos

### 3.1 Marcadores no item [V]

Os 450 itens têm as chaves `fixedOnTop`, `isFeatured`, `hasRealEstateHighlight`, `lastBumpAgeSecs`, `position`. Contagem por fixture:

| Fixture | `fixedOnTop` | `isFeatured` | `hasRealEstateHighlight` | `lastBumpAgeSecs>0` |
| --- | --- | --- | --- | --- |
| A, B | 0 | 0 | 7 | 8 |
| C | 0 | 1 | 5 | 7 |
| D | 0 | 1 | 10 | 11 |
| VG, VT | 0 | 1 | 0 | 2 |
| VA | 0 | 0 | 0 | 0 |
| VC | 0 | 0 | 36 | 36 |
| AA | 0 | 0 | 17 | 18 |

- **`fixedOnTop` é `false` em todos os 450** (a semântica de "fixado no topo" não foi observada: **[NV]**).
- **`hasRealEstateHighlight`** = "destaque" pago de imobiliária. Aparece em blocos consecutivos (em VC, 28 itens seguidos, posições 11 a 38).
- **`isFeatured`** = patrocinado individual, no máximo 1 por página. O anúncio `1554954246` (`isFeatured:true`) aparece em C (posição 28) e em D (posição 29), consultas diferentes: é um patrocinado compartilhado.
- **Slots de publicidade** (7 por página) não têm `listId`: `{"advertisingId":"advertising-desktop-listing-native-direct","deviceType":"desktop"}`. A spec já os descarta com `require: [listId]`.
- `topoVipSelection` é `{"seller":null,"ads":[]}` em todas as fixtures.

### 3.2 O marcador que fecha: `lastBumpAgeSecs` [V]

Cruzando, nas 9 páginas (450 itens), `lastBumpAgeSecs>0` com "id antigo" (listId mais de 5.000.000 abaixo do maior da página) e com as flags:

| `lastBump>0` | id antigo | destaque | patrocinado | itens |
| --- | --- | --- | --- | --- |
| não | não | não | não | **358** |
| sim | sim | sim | não | 79 |
| sim | sim | não | não | 6 |
| sim | não | sim | não | 3 |
| sim | não | não | sim | 4 |

`lastBumpAgeSecs > 0` marca **todos os 92 itens ressuscitados e nenhum dos 358 normais**. Não há item com `lastBump=0` que seja destaque, patrocinado ou de id antigo. Além disso, em cada página `date + lastBumpAgeSecs` é **constante** (um único valor por página; exemplo em A: 485 s acima da data do item mais novo), ou seja, `date` dos itens "bumpados" é o instante do bump, não a publicação original. Em A, o id `1551697406` está na posição 6 com `lastBumpAgeSecs=632`, sem nenhuma flag: só `lastBumpAgeSecs` o revela.

Consequências [V para os números, interpretação marcada]:

- A mediana dos `listId` dos destaques é bem menor que a dos normais (VC: 1480456218 contra 1558338286; D: 1522110133 contra 1558333298). **Anúncios destacados são antigos que voltam ao topo por renovação paga.** Ordem de `listId` ≈ ordem de criação é **[NV]** (consistente com tudo, não provado).
- **`date` na OLX não é "data de publicação"**: é a data efetiva (última renovação) usada na ordenação. Renomear o campo da vertical de `anunciado_em` para algo como `atualizado_em`.

### 3.3 Os ids repetidos entre as páginas 1 e 2 (PoC-1)

**Não consegui reproduzir "3 ids em comum": entre A e D são 2** (`1558334423`, `1558334343`; B é idêntico a A). Os dois são justamente os **dois últimos de A** (posições 48 e 49) e os **dois primeiros de D** (posições 0 e 1), na mesma ordem, **sem nenhuma flag** (`fixedOnTop`, `isFeatured`, `hasRealEstateHighlight` todos `false`, `lastBumpAgeSecs=0`). Datas: A termina em `1796347870, 1796347869`, D começa em `1796347870, 1796347869`.

Explicação consistente com os dados: **a ordenação por data é uma janela deslizante**. Entre o pedido da página 1 e o da página 2, entraram 2 anúncios líquidos acima, o que empurrou os 2 últimos da página 1 para o começo da página 2. O deslocamento de exatamente 2 posições é o sinal. Que o motivo seja inserção de anúncios entre as requisições é **[NV]** (não há log das requisições); `totalOfAds` foi de 358.130 (A) para 358.103 (D) no intervalo, então houve remoções também.

Destaques **não** explicam a repetição. Eles explicam outra coisa: os 0 a 36 itens "ressuscitados" por página (item 3.2).

### 3.4 Como evitar "novidades" falsas

1. **Identidade = `listId`**, nunca posição nem `date`. Já é a decisão do desenho; este estudo a confirma.
2. **Deduplicar por `listId` entre páginas da mesma execução** (a repetição de janela deslizante é esperada).
3. **"Novo" = `listId` ausente do banco**, e não "data recente". Um anúncio antigo renovado tem `date` novo e id velho: pelo banco ele já é conhecido.
4. **Execução-base silenciosa:** a primeira rodada de um monitoramento só grava, sem alertar.
5. **Guardar `lastBumpAgeSecs>0` como `ressuscitado`** e decidir à parte se isso gera alerta (sugestão: não). Um id nunca visto, mas com `lastBump>0` e id antigo, é provavelmente um anúncio antigo que o monitoramento ainda não tinha visto, não uma publicação nova.
6. **Cuidado com paginação durante a execução:** como a janela desliza, ler as páginas em sequência rápida e deduplicar; não tomar a ausência de um id na página N como remoção.
7. Ordenar por "mais recentes" melhora o monitoramento (parar cedo quando uma página inteira já é conhecida), mas o valor exato do parâmetro de ordenação é **[NV]** (item 5.3).

---

## 4. Anúncio que oferece venda e aluguel

### 4.1 Como aparece [V]

Não existe um item com dois preços. O que existe é **o mesmo imóvel publicado duas vezes**, uma por categoria, com o mesmo texto no título. Par encontrado entre VG e AA (título idêntico, ambos em Santos, Boqueirão, 54 m², 1 quarto):

| Campo | `1558338675` (VG) | `1558338712` (AA) |
| --- | --- | --- |
| `subject` | "...venda por R$ 798.000,00 ou aluguel por R$ 5.502,00/mês..." | idêntico |
| `priceValue` / `price` | `R$ 798.000` | `R$ 5.500` |
| `searchCategoryLevelOne` / `listingCategoryId` | `1001` | `1002` |
| `real_estate_type` | `Venda - apartamento padrão` | `Aluguel - apartamento padrão` |
| `url` (final) | `...-1558338675` | `...-1558338712` |
| imagens | arquivos diferentes | arquivos diferentes |
| `oldPrice` | null | null |

Outros dois pares com título idêntico: `1558338427` (venda, R$ 900.000, VA) com `1558338439` (aluguel, R$ 3.705, AA); `1558338426` (venda, R$ 600.000) com `1558338392` (aluguel, R$ 4.850) (`an7.py`, título igual e categorias diferentes: 3 pares nas 9 páginas).

### 4.2 O caso da PoC-1 (página A) [V]

`1558336549`: título "Casa com 4 quartos, 227 m² - venda por R$ 2.000.000,00 ou aluguel por R$ 9.000,01/mês - Vi...". No payload: `priceValue "R$ 8.496"`, categoria `1002`, `real_estate_type "Aluguel - casa em rua pública"`, condomínio `R$ 0`, IPTU `R$ 503`. O R$ 2.000.000 só existe no **título**; o aluguel estruturado (8.496) **diverge do título** (9.000,01). A contraparte de venda não apareceu nas fixtures (nem em A nem nas de venda), então **não sei se existe** [NV].

### 4.3 O que distingue o item

O único discriminador estruturado é a **categoria do item** (`searchCategoryLevelOne` / `listingCategoryId` = `1001` ou `1002`) e o prefixo de `real_estate_type`. **Não há campo estruturado com os dois valores**: `price` e `priceValue` são iguais nos 310 (`price==priceValue`), `oldPrice` é desconto (item 6), e a lista `properties` só tem `category`, `real_estate_type`, `condominio`, `iptu`, `size`, `rooms`, `bathrooms`, `garage_spaces`, `re_features`, `re_complex_features`, `re_types`, além dos dois toggles de campanha (`festival_mudanca`, `re_campaign_fmcn`).

Detectar "oferece os dois" só é possível por **texto do título** (regex em "venda ... aluguel/locação") ou por casamento de pares (mesmo imóvel, listIds distintos).

### 4.4 Efeito sobre D19

**D19 (`preco_venda` e `preco_aluguel`) continua válida, sem mudança, e a regra D18 (nunca ler preço do título) fica reforçada**: se o motor lesse o título, preencheria `preco_venda` e `preco_aluguel` no mesmo item e inventaria um segundo valor que diverge do estruturado.

Recomendações de modelagem [proposta]:

- Cada `listId` preenche **só um** dos dois campos (o da sua categoria). É o que a PoC-2 já faz; não há anúncio estruturado com dois.
- Para a vertical, tratar "mesmo imóvel em duas finalidades" como **relação entre dois anúncios**, não como um anúncio com dois preços. Opcional e heurístico (título igual + cidade + bairro + área + quartos, imagens diferentes entre as duas publicações, então imagem não serve de chave). Marcar como `possivel_par_venda_aluguel`, com baixa confiança. Pareamento exato: **[NV]**.
- Ruído a tratar: nesses anúncios duplos o condomínio e o IPTU vêm como `R$ 1` (6 e 6 ocorrências em 310), claramente valor de preenchimento. Sugiro `condominio`/`iptu` ≤ R$ 1 como "provável placeholder" (sinalizar, não descartar em silêncio), mantendo a regra de D19 de que `0` é diferente de ausente.

---

## 5. Total de resultados e paginação

### 5.1 Campos [V]

```
"pageIndex":1,"totalOfAds":358130,"pageTitle":"Imóveis para alugar SP","pageSize":50,...
```

| Fixture | `pageIndex` | `totalOfAds` | `pageSize` |
| --- | --- | --- | --- |
| A | 1 | 358.130 | 50 |
| D | 2 | 358.103 | 50 |
| C (`ps=1500&pe=4000`) | 1 | 146.291 | 50 |
| VG / VT | 1 | 2.564.050 | 50 |
| VA | 1 | 1.507.544 | 50 |
| VC | 1 | 1.056.491 | 50 |
| AA | 1 | 259.418 | 50 |

`totalOfAds` aparece **uma vez** no payload; `pageSize` uma vez; `pageIndex` duas (a segunda é dentro de `filters`). Não há `totalPages`, `hasNext`, `nextPage`, `lastPage` (busca por essas chaves: zero) [V]. O `topazioQuery` mostra `lim=50&...&o=N` (a query interna usa o mesmo `o`).

### 5.2 O teto de 100 páginas [V para o HTML, NV para o comportamento]

O paginador (no HTML, `<nav>`) tem links para `o=1` até `o=10` ou `11` e dois botões: "Próxima página" e **"Última página" com `href` terminando em `?o=100`**, em A, C, D, VC e VT, mesmo com 146 mil a 2,5 milhões de resultados (`D_query_pagina2.html`: `...estado-sp?o=100" class=...>Última página</a>`). Com `pageSize=50` isso dá **5.000 itens por consulta**. Que `o=101` devolva vazio, repita a 100 ou dê erro é **[NV]**. O comportamento do paginador para resultados abaixo de 5.000 (última página = `ceil(total/50)`) também é **[NV]**, porque nenhuma fixture tem total pequeno.

### 5.3 Parâmetros de consulta que aparecem no `filtersTemplate` [V os nomes; NV os formatos de valor]

| Filtro | Parâmetro | Observação |
| --- | --- | --- |
| página | `o` | `?o=2` testado (PoC-1, caso D) |
| preço | `ps`, `pe` | testado (caso C: `ps=1500&pe=4000`, `filters.price={min,max}`) |
| aluguel com condomínio | `refps`, `refpe` | faixa de `re_rent_full_price` (só em 1002) |
| IPTU | `ips`, `ipe` | |
| tipo (apartamento, casa, quarto) | `ret` | na prática vai como segmento de caminho (`/apartamentos/`) |
| subtipo | `rts` | |
| quartos, banheiros, vagas | `ros`, `bas`, `gsp` | valor 0 a 5, "5+" |
| área | `ss`, `se` | |
| detalhes do imóvel e do condomínio | `rfs`, `rcf` | |
| anunciante | `f` | `company_ad`: Ambos, `0` Particular, `1` Profissional |
| ordenação | `sp`, `sf` | opções `relevance`, `date`, `price`, `biggest_price`; qual dos dois leva qual valor é **[NV]** |

O robots.txt (D17) bloqueia `o=`, `ps=`/`pe=`, `rs=`/`re=` e `sf=`; `rs`/`re` não aparecem neste template (provavelmente são o filtro de área/ano de outra época: **[NV]**).

### 5.4 Proposta para `stop_when`

`stop_when: any` de:
1. página sem itens com `listId` (lista vazia);
2. `pageIndex >= ceil(totalOfAds / pageSize)`, lendo `totalOfAds`/`pageSize` da página 1;
3. `pageIndex >= max_pages` (padrão 100, teto observado no paginador);
4. (monitoramento, ordenado por data) uma página inteira de ids já conhecidos e não ressuscitados.

---

## 6. Outros campos úteis, hoje não extraídos

Estatísticas sobre os 310 anúncios únicos [V]:

| Campo | Observado | Vale entrar? |
| --- | --- | --- |
| `oldPrice` | não nulo em 13 de 310 (`R$ 2.300` com `priceValue R$ 2.000`; `R$ 950.000` com `R$ 949.000`; `R$ 4.500.000` com `R$ 4.000.000`) | **Sim.** É o único sinal nativo de redução de preço; histórico próprio do banco (S3) continua sendo a fonte principal. |
| `priceReductionBadge` | `false` nos 310 (mesmo com `oldPrice`) | **Não.** Não funciona como sinal. |
| `lastBumpAgeSecs` | `>0` em 92 de 450 itens; marca ressuscitados (3.2) | **Sim**, como `ressuscitado` booleano. |
| `hasRealEstateHighlight`, `isFeatured` | ver 3.1 | **Sim**, `destaque`/`patrocinado` (informativo, não filtro). |
| `professionalAd` | `true` em 304, `false` em 6 | **Sim, mas pouco discriminante:** praticamente todo anúncio de imóvel é profissional. Útil como filtro "particular" (2% da amostra). |
| nome do anunciante | `olxPay.transactionalSellerName` preenchido nos 310 (`Escodelar Inteligencia Imobilier` em 115, `Unike Imóveis Ltda` em 50). O campo está aninhado em `olxPay` apesar de `olxPay.enabled=false` | **Sim:** um único anunciante responde por 37% da amostra, o que justifica o campo (e um filtro de exclusão por anunciante). Nome do caminho é frágil: **[NV]** se continuará nesse lugar. |
| `imageCount` | igual a `len(images)` nos 310; mínimo 1, máximo 20 | **Sim**, barato, ajuda a ordenar por qualidade do anúncio. |
| `images[*].original` / `originalWebp` | dois formatos por foto | Guardar só a primeira (já feito); `webp` é opcional. |
| `re_features` | em 270 de 310 (Área de serviço, Churrasqueira, Piscina, Varanda, Ar condicionado, Mobiliado) | **Sim**, lista; viabiliza filtro de "mobiliado", "aceita pet" etc. Valores separados por vírgula numa string. |
| `re_complex_features` | em 261 de 310 (Aceita pet 188, Elevador, Piscina, Condomínio fechado) | **Sim**, idem. |
| `re_types` (subtipo) | em 309 de 310 (Padrão 268, Casa de condomínio 28, Cobertura, Loft, Kitnet) | **Sim**, mais fino que `real_estate_type`. |
| `listingCategoryId` / `searchCategoryLevelOne` | `1001`/`1002` em todos | **Sim:** é a finalidade estruturada, melhor que o prefixo de texto de `real_estate_type` (D19). |
| `url` | `https://sp.olx.com.br/{macro-região}/imoveis/...-{listId}` | **Sim**: derivar `regiao_olx` (macro-região) e o link canônico. |
| `locationDetails.ddd` | 310 de 310 | **Sim** (filtro grosseiro de cidade antes de existir o mecanismo definitivo). |
| `date` | epoch; é data efetiva (bump), ver 3.2 | **Sim, renomeado** (`atualizado_em`). |
| `isChatEnabled`, `isOnline` | `true` em 116 e 2 | Não. |
| `videoCount`, `view360.url` | 0 e nulo nos 310 | Não (nesta amostra). |
| `zapDetails`, `matchingAds`, `userGoogleRating`, `olxPay*`, `olxDelivery`, `vehicle*`, `carSpecificData` | nulos ou irrelevantes | Não. |
| **Coordenadas** | **nenhuma chave de latitude, longitude ou geo** em nenhuma fixture | **Não existem** no payload da listagem. Geocodificação por bairro ficaria fora do payload (e da regra D18). Se a página do anúncio traz coordenadas: **[NV]**. |

`price` e `priceValue` são iguais nos 310 (campo duplicado). `condominio` e `iptu` com placeholder `R$ 1` em 6 e 6 anúncios (4.4).

---

## 7. Proposta: como a spec YAML deve mapear localização e categorias

### 7.1 Princípios

1. **Localização e categoria são parâmetros da busca, não campos do anúncio.** Ficam num bloco `search`, separado de `fields`.
2. **A spec não deve derivar slug de região/cidade.** Não há regra. O caminho de localização é um **literal por busca** (ou vem de um catálogo de localidades), com o filtro pós-extração como garantia.
3. **A categoria é mapeada por tabela** (código, caminho, subtipos), copiada do `categoriesList`; subtipos só onde o filtro os oferece.
4. **O motor valida a resposta contra o pedido** (`expect`), porque a OLX descarta em silêncio o que não entende (2.3, 1.5).

### 7.2 Esboço (a validar com Pydantic; dados marcados [V] vêm das fixtures)

> **Nota (2026-12-07):** os `fields` deste esboço foram superados por D48 e D52; `search`, `pagination` e `expect` seguem D65 e D78 a D83.

```yaml
source: olx-imoveis
robots_policy: ignore                      # D17

search:
  base_url: https://www.olx.com.br
  # caminho = /{categoria.path}[/{subtipo}]/estado-{uf}[/{local_path}]
  categories:                              # [V] categoriesList
    aluguel:        { code: 1002, path: imoveis/aluguel,                subtypes: { apartamentos: 1020, casas: 1040, quartos: 1060 } }
    venda:          { code: 1001, path: imoveis/venda,                  subtypes: { apartamentos: 1020, casas: 1040 } }
    temporada:      { code: 1080, path: imoveis/temporada }              # payload [NV]
    terrenos:       { code: 1100, path: imoveis/terrenos }               # payload [NV]
    comercial:      { code: 1120, path: imoveis/comercio-e-industria }   # payload [NV]
    lancamentos:    { code: 1140, path: imoveis/lancamentos }            # payload [NV]
  location:
    state:    { template: "estado-{uf}" }  # [V] estado sempre funciona
    # Região, cidade e bairro: sem regra. A busca informa o caminho literal
    # (ex.: "sao-paulo-e-regiao/outras-cidades/guarulhos") ou nada (= estado inteiro).
    # ATENÇÃO: nível região foi redirecionado para o estado na PoC-1/3; nível cidade: NV.
    path_param: local_path
    post_filter:                           # D20: garantia, vale mesmo se o caminho funcionar
      uf:           locationDetails.uf
      municipality: locationDetails.municipality
      neighbourhood: locationDetails.neighbourhood
      ddd:          locationDetails.ddd    # opcional, filtro grosso
  query:                                    # [V] nomes; formatos de valor NV
    page: o
    price_min: ps
    price_max: pe
    rooms: ros
    bathrooms: bas
    parking: gsp
    area_min: ss
    area_max: se
    iptu_min: ips
    iptu_max: ipe
    advertiser: f
    sort: sf                                # NV: confirmar sp x sf e valores

meta:                                       # escalares do payload (rsc_json, 1ª ocorrência)
  total:      totalOfAds
  page_size:  pageSize
  page_index: pageIndex                     # 1ª ocorrência (a 2ª é de "filters")
  category:   selectedCategory.value        # ou selectedCategoryCode
  canonical:  canonicalUrl
  state_id:   filters.loc_state_id

expect:                                     # falha alto em vez de servir dado de outra categoria/local
  category_code_equals: "{categories[x].code}"        # pegaria /venda/terrenos (veio 1001, esperado 1100)
  canonical_starts_with: "{base_url}/{categories[x].path}"
  listing_url_contains_location: false      # reservado: quando cidade/região funcionarem, comparar breadcrumbs[-1].path

pagination:
  param: o
  start: 1
  total_path: meta.total
  page_size_path: meta.page_size
  max_pages: 100                            # [V] "Última página" = o=100; comportamento além disso NV
  stop_when:
    - items_empty
    - page_ge_total_pages
    - page_ge_max_pages
    - all_ids_known                         # só em monitoramento, com sort por data

fields:
  # ... os da PoC-2, mais:
  finalidade:     { path: listingCategoryId, map: { "1001": venda, "1002": aluguel } }   # [V] em vez do prefixo de real_estate_type
  atualizado_em:  { path: date, parse: [epoch_to_iso] }       # [V] é bump, não publicação
  ressuscitado:   { path: lastBumpAgeSecs, parse: [int_first, gt_zero] }
  destaque:       { path: hasRealEstateHighlight }
  patrocinado:    { path: isFeatured }
  preco_antigo:   { path: oldPrice, parse: [money_br] }
  anunciante:     { path: olxPay.transactionalSellerName }
  n_fotos:        { path: imageCount }
  regiao_olx:     { path: url, parse: [url_region] }          # normalizador novo: 1º segmento após o host
  ddd:            { path: locationDetails.ddd }
# attributes.map acrescenta: re_features, re_complex_features, re_types (listas separadas por vírgula)
```

Observações sobre o esboço:

- `parse` e `map` com `gt_zero`, `url_region` e `map:` pedem **novos normalizadores nomeados** (o catálogo atual tem `money_br`, `area_m2`, `int_first`, `epoch_to_iso`, `str`).
- `expect` é a peça que o desenho original não tinha e que o estudo mostra ser necessária. O dado de entrada (o que pedimos) fica na execução; o que a página diz que serviu (`meta.category`, `meta.canonical`) é comparado. Falha vira erro explícito, não lista vazia nem dados de outra categoria (alinha com o achado do Busca-rodas "erro de rede virando lista vazia").
- O catálogo de localidades (nome, UF, caminho literal) fica **fora da spec do motor**, como dado da vertical/plataforma (`verticals/imoveis/locais.yaml`), semeado a partir do rodapé e das descobertas da seção 8.
- Enquanto cidade/bairro não funcionarem por URL, a busca de uma cidade lê o estado todo, descarta no `post_filter` e fica limitada às 100 páginas. Isso é o D20 e continua provisório. Combinar com `ps`/`pe` e `ret` (faixas estreitas) reduz o descarte.

---

## 8. O que ainda exigiria requisição nova (com a mínima necessária)

Todas à OLX, a partir da máquina do usuário, **com autorização**. Sugestão: uma única rodada, 7 requisições, espaçadas 7 a 11 s, `curl_cffi` perfil `chrome110`, `allow_redirects=False` na primeira para ver `Location`.

| # | Pergunta | Requisição mínima | O que ler |
| --- | --- | --- | --- |
| R1 | O nível **cidade** é respeitado ou também é descartado? Qual o status/`Location` do nível região? | `GET /imoveis/aluguel/apartamentos/estado-sp/sao-paulo-e-regiao/outras-cidades/guarulhos` (link do rodapé), com `allow_redirects=False` | status, `Location`, `filters`, `locations`, `breadcrumbs`, `topazioQuery`, `locationDetails.municipality` dos 50 itens |
| R2 | O nível **região** devolve redirecionamento (e para onde)? | `GET /imoveis/aluguel/apartamentos/estado-sp/sao-paulo-e-regiao`, `allow_redirects=False` (mesma sessão de R1) | status e `Location` (o registro atual só tem o `final_url` da PoC-3) |
| R3 | Payload de **terrenos** (`1100`) | `GET /imoveis/terrenos/estado-sp` | `selectedCategory`, `real_estate_type`, `properties`, `filtersTemplate.slug`, `totalOfAds` |
| R4 | Payload de **comércio** (`1120`) | `GET /imoveis/comercio-e-industria/estado-sp` | idem, e se há subtipos/finalidade |
| R5 | **Teto de paginação** | `GET /imoveis/aluguel/estado-sp?o=101` | vazio, repete a 100, 4xx? |
| R6 | **Fim da lista** em resultado pequeno | `GET /imoveis/aluguel/estado-sp?ps=25000&pe=26000` (faixa estreita) ou outra que dê menos de 5.000 | `totalOfAds`, `href` da "Última página", última página real |
| R7 | **Falha silenciosa para slug de cidade inventado** (valida o `expect`) | `GET /imoveis/aluguel/estado-sp/sao-paulo-e-regiao/outras-cidades/cidade-inexistente-xyz` | 404 ou fallback |

Opcionais (mesma rodada, se o custo valer): `lancamentos` (`1140`) e `temporada` (`1080`), uma requisição cada, só com o mesmo critério de R3.

**Sem requisição automatizada (o usuário faz no próprio navegador, custo zero para a OLX):**

- **Bairro e seletor de localização:** abrir a OLX, usar o seletor de localidade até um bairro e **copiar a URL final**. Também o painel de rede do navegador mostra o endpoint de busca de localidades. Isso resolve o que as fixtures não mostram: o formato do slug de bairro e o endpoint do seletor.
- **Parâmetro de ordenação:** escolher "Mais recentes" e copiar a URL (resolve `sp` contra `sf`).
- Alternativa se for preferível automatizar: o JS do seletor é um chunk em `static.olx.com.br/.../_next/static/chunks/*.js`, listado no HTML (por exemplo `0faeg59du51qx.js`). Baixar o chunk é mais uma requisição (a um host estático, não à listagem); **não** feito.

---

## 9. Pontos que divergem do registro (00-decisoes.md)

- **"3 ids em comum" (PoC-1/PoC-2):** reproduzi **2** entre A e D (e entre B e D). Possível diferença de contagem; a causa continua sendo janela deslizante.
- **"a confirmar: slots sem `listId` são publicidade"** já estava resolvido; este estudo acrescenta que a marca real de patrocínio é `isFeatured` e a de destaque pago é `hasRealEstateHighlight`, e que **`lastBumpAgeSecs>0`** pega os dois mais os ressuscitados sem flag.
- **`anunciado_em`** (PoC-2) não é data de publicação: é a data da última renovação.
- **Região descartada:** valia também para a PoC-1 (A a D), não só para a PoC-3.

## 10. Resumo das descobertas que mudam o desenho

1. O **estado** é o único recorte confiável por URL hoje; cidade e bairro dependem de R1 e do passo manual da seção 8.
2. **Terrenos e comércio têm rota própria** (`1100`, `1120`); `finalidade` deve vir de `listingCategoryId`.
3. Para não gerar novidades falsas: identidade por `listId`, execução-base silenciosa, `lastBumpAgeSecs>0` = ressuscitado, `date` = última renovação.
4. **O "anúncio de venda e aluguel" são dois anúncios**; D19 e D18 ficam como estão.
5. **A paginação tem teto provável de 100 páginas**; o `stop_when` precisa de `totalOfAds`, `pageSize` e `max_pages`.
6. **A OLX falha em silêncio**; a spec precisa de um bloco `expect` que compare o que a página diz que serviu com o que foi pedido.
