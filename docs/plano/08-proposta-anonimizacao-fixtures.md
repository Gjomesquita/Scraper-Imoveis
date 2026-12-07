# Proposta: reduzir e anonimizar as fixtures da OLX (2026-12-07)

Responde à pendência da D26 ("payload reduzido e anonimizado no repositório"): qual é a regra concreta. **Aprovada em 2026-12-07 (D41).** Os números abaixo vêm das 9 fixtures atuais (`poc1/fixtures` e `poc3/fixtures`), lidas com o extrator da PoC-2, sem nenhuma requisição nova.

## O que as fixtures têm hoje

| Fato | Valor |
| --- | --- |
| Tamanho | 9 arquivos HTML de cerca de 1 MB cada; só o array `ads` pesa 250 KB por página |
| Itens com `listId` | 450 (310 ids distintos: as páginas se sobrepõem); mais 63 slots de publicidade sem `listId` |
| Campos por item | cerca de 44; a spec e o DDL (S3, C14) usam só uma pequena parte |
| Nome do vendedor | `olxPay.transactionalSellerName` vem preenchido nos 450 itens, 89 nomes distintos. **10 itens têm `professionalAd = false`**, ou seja, o nome tende a ser de pessoa física |
| Telefone, e-mail, CPF/CNPJ, "whatsapp", "creci" ou link no título | 0 ocorrências nos 450 títulos |
| Fotos | até 18 URLs por item, apontando para fotos reais de imóveis na CDN da OLX |
| `properties` | 13 nomes; a spec lê 7 (`category`, `re_features`, `re_complex_features`, `re_types`, `festival_mudanca` e `re_campaign_fmcn` não são lidos) |

O risco concreto está em **dados pessoais do vendedor** e em **conteúdo de terceiros** (fotos, texto livre). Nas 9 fixtures não achei `set-cookie`, `csrf`, `token`, `accessToken`, `Bearer` nem `sessionId`; as PoCs gravam só o corpo da resposta, sem cabeçalhos da requisição.

## Regras propostas

### 1. Lista de permissão, não lista de bloqueio

Cada item guarda **só** os campos abaixo; qualquer outro é descartado. Campo novo da OLX no futuro nunca entra sem alguém decidir.

| Mantido | Por quê |
| --- | --- |
| `listId`, `url` | identidade e link (veja a regra 3) |
| `subject` | exibição e teste de que o título não vira dado (D18) |
| `priceValue`, `oldPrice` | preço e preço anterior (C14) |
| `listingCategoryId` | finalidade (D32) |
| `properties` (só `condominio`, `iptu`, `size`, `rooms`, `bathrooms`, `garage_spaces`, `real_estate_type`) | atributos que a spec lê |
| `location`, `locationDetails` | filtro de cidade e bairro (D20); sem `ddd` |
| `date`, `lastBumpAgeSecs` | data da renovação e anúncio ressuscitado |
| `isFeatured`, `hasRealEstateHighlight`, `fixedOnTop` | flags de destaque (C14) |
| `professionalAd` | atributo da vertical |
| `images` | só a primeira, com URL trocada (regra 4) |

**Saem:** `olxPay` inteiro (nome do vendedor), `userGoogleRating`, `userGoogleReviewsVisible`, `isChatEnabled`, `isOnline`, `isFavorited`, `view360`, `zapDetails`, `matchingAds`, `olxDelivery`, `carSpecificData`, `vehicle*`, `installments`, `position`, `imageCount`, `videoCount`, `category*`, `searchCategory*`, `price` (duplica `priceValue`), `locationDetails.ddd` e as `properties` não lidas.

### 2. Texto livre passa por limpeza

`subject` e `location` passam por um filtro que troca por marcadores: telefone (`[TEL]`), e-mail (`[EMAIL]`), CPF e CNPJ (`[DOC]`), endereço de site (`[URL]`) e a palavra "creci" seguida de número. O teste de CI (regra 7) garante que nenhum padrão sobrou.

### 3. Identificadores trocados de forma consistente

- `listId` vira um número de fixture (por exemplo `9000000001` em diante) e a **mesma troca vale em todos os arquivos do lote**, para que a sobreposição entre páginas (2 ids repetidos entre as páginas 1 e 2) continue testável.
- O fim da `url` (que termina com o `listId`) e o trecho `slug-do-titulo` são reescritos com o mesmo id novo.
- A tabela "id real → id da fixture" **não é guardada no repositório** (fica em `fixtures/raw/`, ignorada pelo git). Sem ela não dá para ir do id da fixture ao anúncio real; os ids numéricos curtos da OLX seriam fáceis de adivinhar com uma função determinística aberta.

### 4. Fotos viram marcador

`images[0].original` e `originalWebp` viram `https://img.fixture.invalid/<n>.jpg` e `.webp`. Mantém a estrutura (a spec lê `images.0.original`), não aponta para foto real e não aciona download.

### 5. Seleção de itens em vez de página inteira

- **1 fixture de página completa por assunto** (aluguel e venda), com os 50 itens e `totalOfAds`, para testar contagem, paginação e os 7 slots de publicidade (cerca de 80 KB cada).
- **Fixtures de caso** com 5 a 10 itens escolhidos de propósito, cada uma com um nome que diz o caso: aluguel sem `real_estate_type`, condomínio `0`, IPTU ausente, `lastBumpAgeSecs > 0`, `oldPrice` preenchido, `isFeatured` verdadeiro, finalidade só pelo `listingCategoryId`, venda com valor alto, item sem `listId`.
- A quantidade total fica na casa de 300 KB, contra 9 MB de HTML hoje.

### 6. Formato: HTML mínimo com o mesmo `self.__next_f.push`

A fixture reduzida continua sendo um HTML pequeno com o payload no formato RSC, para que o teste exercite o **extrator `rsc_json` de verdade**. Um JSON puro testaria outra coisa. Ela carrega `totalOfAds` e `pageSize` no próprio payload, para o teste de "zero legítimo" (S2-5).

Cada fixture ganha um arquivo `.meta.json` ao lado com: data da captura, categoria, número da página, parâmetros da busca (sem cookie nem cabeçalho) e a versão do redutor.

### 7. Ferramenta e teste de contrato

- `tools/reduzir_fixture.py` (no repositório, determinística): HTML bruto → fixture reduzida + `.meta.json`. A mesma entrada gera a mesma saída (a troca de ids usa a tabela do lote).
- `tests/test_fixtures_anonimas.py`, que roda em toda execução do CI e falha se, em qualquer fixture:
  1. sobrar chave fora da lista de permissão;
  2. aparecer padrão de telefone, e-mail, CPF/CNPJ ou URL fora de `fixture.invalid`;
  3. houver `listId` fora da faixa de fixture;
  4. o arquivo passar de 120 KB;
  5. faltar o `.meta.json`.
- `fixtures/raw/` entra no `.gitignore` (HTML original completo, só na máquina de quem capturou).

### 8. Aviso sobre conteúdo de terceiros

O repositório é Apache-2.0, mas o conteúdo das fixtures (títulos, preços, bairros) é de anunciantes da OLX. A redução ao mínimo e a troca de ids e fotos diminuem o risco, mas não o eliminam. Registrar no `README` das fixtures que são dados públicos reduzidos para teste, sem fotos, sem identificação de vendedor, e que os Termos de Uso da OLX não foram verificados (mesma ressalva do PRD).

## O que fica de fora desta proposta

- **Fixtures de terrenos e comércio:** só depois da rodada autorizada de requisições (as atuais só cobrem apartamentos e casas).
- **Fixtures de bloqueio** (403, página de desafio, 429): são sintéticas, escritas à mão; não têm dado de terceiros.
- **Atualizar as fixtures quando a OLX mudar o payload:** é o fluxo normal (recapturar, rodar `reduzir_fixture.py`, conferir o diff); não muda a regra.

## Decisão

Aprovado: (1) lista de permissão de campos; (2) limpeza de texto livre; (3) troca consistente de ids com a tabela fora do repositório; (4) fotos como marcador; (5) página completa por assunto mais fixtures de caso; (6) HTML mínimo com `self.__next_f.push`; (7) ferramenta e teste de contrato no CI; (8) aviso de conteúdo de terceiros.
