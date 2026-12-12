# Dicionário de dados (2026-12-07)

Explica cada coluna de cada tabela do banco SQLite do Scraper-Imoveis, na versão do DDL tipado (decisões D36, D37 e D38; arquivo `ddl-v2/migrations/0001_inicial.sql`): as 9 tabelas do estudo S3 (`04-estudo-modelo-de-dados-sqlite.md`) revisadas, mais o catálogo (`vertical`, `dominio`, `fonte`, `tipo_imovel`), a ligação `monitoramento_fonte` e a saúde da fonte (`fonte_saude`, `requisicao_log`), 16 tabelas no total com a `schema_version`. Antes das tabelas, dois conceitos que aparecem em várias colunas: `STRICT` e execução pulada.

## 1. Convenções do banco

| Convenção | Regra | Por quê |
| --- | --- | --- |
| Datas e horas | `TEXT` ISO-8601 em UTC com `Z`, como `2026-12-04T10:00:00Z`. Cada coluna tem `CHECK` de formato (`GLOB`) e de validade (ida e volta por `strftime`: 31 de fevereiro é rejeitado, pois o SQLite o normalizaria para 3 de março) | A ordem alfabética é a cronológica, então `ORDER BY` e `>=` funcionam sem função de data (C9). Não existem `TIME`, `DATETIME` nem `DATE` em tabela `STRICT` (D38) |
| Hora do dia | `INTEGER` em minutos desde 00:00, com `CHECK BETWEEN 0 AND 1439` (`hora_diario_min`) | Mesma unidade de `frequencia_min`; hora inválida como `29:59` não é representável (D38) |
| Chaves estrangeiras | Ligadas em toda conexão (`PRAGMA foreign_keys=ON`) | Fonte, vertical e tipo de imóvel inexistentes viram erro do banco (D37) |
| Conjuntos | Fechados e controlados pelo código: `CHECK (... IN (...))` com `StrEnum` e teste de paridade. Abertos (vertical, fonte, domínio, tipo de imóvel): tabela de lookup | Mudar um `CHECK` no SQLite exige recriar a tabela; um lookup cresce com `INSERT` |
| Dinheiro | `INTEGER` em centavos, colunas `*_cent` | Evita decimal binário: `2300.0` e `2299.9999999` seriam estados diferentes (C1) |
| Booleanos | `INTEGER` 0 ou 1, com `CHECK` | O SQLite não tem tipo booleano |
| JSON | `TEXT` com `CHECK (json_valid(...))` | O SQLite não tem tipo JSON; o `CHECK` recusa texto que não seja JSON |
| `STRICT` | Todas as tabelas | Ver seção 2 |

## 2. O que o `STRICT` garante

Por padrão o SQLite não obriga o tipo declarado da coluna. Ele tem só "afinidade": tenta converter o valor e, se não consegue, **guarda como veio**. Uma coluna `INTEGER` aceita o texto `'abc'` sem erro, e o erro só aparece mais tarde, quando uma conta ou uma comparação dá resultado errado.

Com `CREATE TABLE ... STRICT` (SQLite 3.37 ou mais novo) o tipo declarado passa a ser obrigatório: o valor é convertido só se a conversão não perder informação; senão o `INSERT` falha na hora. Os tipos permitidos ficam restritos a `INTEGER`, `REAL`, `TEXT`, `BLOB` e `ANY`.

| Valor gravado | Sem `STRICT` | Com `STRICT` |
| --- | --- | --- |
| `'abc'` em coluna `INTEGER` | Guarda o texto | Erro |
| `2300.5` em coluna `INTEGER` (centavos) | Guarda `2300.5`, um decimal que não devia existir | Erro |
| `'2300'` em coluna `INTEGER` | Converte para `2300` | Converte para `2300` |
| `2300.0` em coluna `INTEGER` | Converte para `2300` | Converte para `2300` |

O que isso protege neste projeto:

- **Dinheiro em centavos.** A chave de estado da `oferta` compara igualdade e `total_mensal_cent` soma. Se um preço em reais (decimal) entrasse por engano numa coluna `*_cent`, um banco sem `STRICT` guardaria o decimal e a comparação de estado ou a soma daria errado sem aviso. O `STRICT` transforma esse engano em erro no `INSERT`.
- **Datas.** O formato `TEXT` em UTC só funciona se toda data for texto. Um número no lugar de uma data quebraria a ordenação alfabética.
- **Extração do scraper.** O payload da OLX muda sem aviso. Um campo que passe a vir como texto onde se esperava número é apanhado na gravação, e não meses depois num gráfico de preço.

O que o `STRICT` **não** faz: não valida valores (isso é dos `CHECK`), não valida o formato do texto (as datas são conferidas pelos `CHECK` próprios) e não impede `NULL` (isso é do `NOT NULL`).

Custo: exige SQLite 3.37 ou mais novo (decisão C12). O alternativo seria remover o `STRICT` e aceitar o 3.31. O ambiente de teste tem 3.53.1.

## 3. O que é a execução pulada

Uma execução **pulada** é uma tentativa de verificação que o sistema decide **nem começar**, porque a fonte está sendo protegida. Nenhuma requisição é feita à OLX. Há dois motivos, ambos do estudo S2:

| Motivo (`outcome` no S2) | Quando acontece |
| --- | --- |
| `skipped_breaker` | O disjuntor da fonte está `aberto`. Ele abre depois de 2 respostas 403 seguidas, 3 respostas 429 ou 5 falhas de rede, e a pausa começa em 30 min, dobrando até 6 h |
| `skipped_budget` | O orçamento de requisições acabou: no máximo 12 por execução e 90 por hora |

Por que é diferente de `falha`:

- Uma `falha` é uma tentativa que foi feita e não deu dado utilizável. Ela alimenta o disjuntor: conta como mais um 403, por exemplo.
- Uma `pulada` não tocou na fonte. Se fosse gravada como `falha`, o disjuntor aberto contaria falhas contra si mesmo e a pausa nunca terminaria.
- Nenhuma das duas prova que um anúncio sumiu. Só `ok` conta para o "sumiço" (ausente em 3 verificações `ok` seguidas, C6, e regra S2-6). Gravar a pulada com um status próprio, `pulada`, torna essa regra visível no banco.

Exemplo: a OLX devolve 403 em duas execuções seguidas. O disjuntor abre por 30 min. A execução agendada 10 min depois é gravada como `pulada` (motivo "disjuntor aberto"), sem requisição, sem contar falha e sem mexer no que o monitoramento já sabe dos anúncios. Passados os 30 min, uma única sonda testa a fonte (estado `meio_aberto`).

A `pulada` é o quarto valor de `verificacao.status` (`ok`, `parcial`, `falha`, `pulada`) no DDL tipado (D37).

## 4. Tabelas e colunas

Legenda: **obrigatória** = `NOT NULL`. Colunas sem "obrigatória" aceitam `NULL`.

### 4.1 `schema_version`

Controle das migrações. É criada pelo executor de migrações antes da primeira migração.

| Coluna | Tipo | Significado |
| --- | --- | --- |
| `versao` | INTEGER, chave primária | Número da migração (o `NNNN` do arquivo `NNNN_nome.sql`) |
| `nome` | TEXT, obrigatória | Nome do arquivo da migração |
| `checksum` | TEXT, obrigatória | SHA-256 do arquivo. Se alguém editar uma migração já aplicada, o checksum não bate e o executor recusa |
| `aplicado_em` | TEXT, obrigatória | Quando a migração foi aplicada (UTC) |

### 4.2 `monitoramento`

Uma busca salva. Os parâmetros ficam em JSON validado pelo Pydantic da vertical, e não em colunas, para que outro assunto (outra vertical) não precise mudar a tabela.

| Coluna | Tipo | Significado |
| --- | --- | --- |
| `id` | INTEGER, chave primária | Identificador do monitoramento |
| `vertical_id` | INTEGER, obrigatória | Assunto do monitoramento (chave estrangeira para `vertical`), hoje `imoveis` |
| `titulo` | TEXT, obrigatória | Nome dado pelo usuário. O `CHECK` recusa título vazio ou só com espaços |
| `estado` | TEXT, obrigatória, padrão `ativo` | `ativo`, `pausado` ou `arquivado` (I6) |
| `frequencia_min` | INTEGER, obrigatória | Frequência em minutos, de 5 a 10080. Os presets da tela (`30m`, `1h`, `diario` = 1440) são da interface |
| `hora_diario_min` | INTEGER | Hora da execução diária, em minutos desde 00:00 UTC (0 a 1439; a tela converte para `HH:MM`). O `CHECK` final exige que exista quando `frequencia_min = 1440` |
| `notificar` | INTEGER 0/1, obrigatória, padrão 1 | Liga ou desliga a notificação push deste monitoramento |
| `parametros_json` | TEXT, obrigatória | Objeto JSON com os filtros da busca (finalidade, tipo, cidades, bairros, faixa de preço...), validado pelo Pydantic da vertical (C13) |
| `parametros_versao` | INTEGER, obrigatória, padrão 1 | Versão do formato desse JSON. Quando o formato mudar, o código migra os JSONs antigos |
| `opcoes_json` | TEXT, obrigatória, padrão `{}` | Ajustes por monitoramento, como `{"queda_min_cent":100,"sumico_apos":3}` |
| `referencia_cidade` | TEXT | Cidade de referência para calcular distância (I11). *Nota 2026-12-12 (D119): sem uso; a coluna fica, vazia* |
| `referencia_uf` | TEXT | UF da cidade de referência: duas letras maiúsculas (`GLOB`). *Nota 2026-12-12 (D119): sem uso* |
| `ultima_execucao_em` | TEXT | Quando a última verificação rodou (UTC) |
| `ultima_falha_em` | TEXT | Quando a última verificação falhou |
| `ultima_falha_msg` | TEXT | Mensagem dessa falha, para mostrar na tela |
| `criado_em` | TEXT, obrigatória | Criação do monitoramento |
| `atualizado_em` | TEXT, obrigatória | Última edição |

### 4.3 `verificacao`

Uma execução (busca mais gravação) de um monitoramento.

| Coluna | Tipo | Significado |
| --- | --- | --- |
| `id` | INTEGER, chave primária | Identificador. A ordem dos ids é usada para saber "depois de qual verificação" |
| `monitoramento_id` | INTEGER, obrigatória | Monitoramento dono. Apagar o monitoramento apaga as verificações |
| `origem` | TEXT, obrigatória, padrão `agendada` | `agendada` (pelo agendador) ou `manual` (o usuário clicou) |
| `status` | TEXT, obrigatória | `ok`: todas as páginas previstas foram buscadas, sem bloqueio. `parcial`: parou antes (limite de páginas ou erro numa página). `falha`: nada utilizável. `pulada`: nem tentou (disjuntor aberto ou orçamento esgotado). Só `ok` conta para o "sumiço". *Nota 2026-12-11 (D97): parar por `max_pages` não é `parcial`; `ok`/`ok_empty_*` viram `ok`, `partial` vira `parcial`, `failed` vira `falha` e `skipped_*` viram `pulada`* |
| `baseline` | INTEGER 0/1, obrigatória, padrão 0 | 1 nas execuções até a primeira `ok` do monitoramento. Elas povoam a base sem gerar novidade (evita 50 notificações na primeira execução, C3) |
| `iniciada_em` | TEXT, obrigatória | Início da execução |
| `finalizada_em` | TEXT | Fim. `NULL` enquanto a execução roda ou se o processo caiu |
| `paginas` | INTEGER, obrigatória | Páginas buscadas. Esta coluna e os contadores abaixo não aceitam valor negativo |
| `itens_brutos` | INTEGER, obrigatória | Itens encontrados no payload, incluindo slots de publicidade |
| `itens_validos` | INTEGER, obrigatória | Itens que sobraram depois de descartar publicidade e itens sem `listId` |
| `itens_filtrados` | INTEGER, obrigatória | Itens descartados pelo filtro de cidade e bairro depois da extração (D20, C10) |
| `novos` | INTEGER, obrigatória | Anúncios vistos pela primeira vez neste monitoramento |
| `quedas` | INTEGER, obrigatória | Quedas de preço detectadas |
| `reaparecidos` | INTEGER, obrigatória | Anúncios que tinham sumido e voltaram |
| `estatisticas_json` | TEXT | Objeto completo de estatísticas do motor (M9): `outcome`, tipos de falha, requisições, disjuntor, orçamento |
| `erro` | TEXT | Mensagem de erro principal, se houve |

Índice `idx_verificacao_mon (monitoramento_id, id DESC)`: última verificação `ok`, contagem de `ok` depois de um id (sumiço) e histórico.

### 4.4 `anuncio`

A identidade estável de um anúncio na fonte. Só o que não muda (ou muda raramente) fica aqui; preço e atributos ficam em `oferta`.

| Coluna | Tipo | Significado |
| --- | --- | --- |
| `id` | INTEGER, chave primária | Identificador interno |
| `fonte_id` | INTEGER, obrigatória | Fonte do anúncio (chave estrangeira para `fonte`). A vertical do anúncio vem de `fonte.vertical_id`, então não pode divergir da fonte |
| `codigo_na_fonte` | TEXT, obrigatória | Identificador do anúncio na fonte (o `listId` da OLX). É `TEXT` para não assumir que toda fonte usa número |
| `link` | TEXT, obrigatória | Endereço do anúncio. **Não é a identidade**: o endereço pode mudar (o slug acompanha o título) e é atualizado no lugar |
| `titulo` | TEXT, obrigatória | Título, só para exibição. Nunca é fonte de preço ou atributo (D18) |
| `imagem` | TEXT | Endereço da primeira imagem |
| `chave_similaridade` | TEXT | Reservada para achar o mesmo imóvel em fontes diferentes. Não é usada no MVP |
| `primeira_vez` | TEXT, obrigatória | Primeira vez que qualquer monitoramento viu o anúncio |
| `ultimo_visto` | TEXT, obrigatória | Última vez que alguma verificação o viu. Base da retenção |

Restrição `UNIQUE (fonte_id, codigo_na_fonte)`: é a identidade do anúncio e atende o "inserir ou atualizar" de cada item.

### 4.5 `oferta`

O **estado** de um anúncio ao longo do tempo (preço, atributos, local). É global, não por monitoramento: o preço é um fato do anúncio. Só ganha linha nova quando algum campo da chave de estado muda, então não cresce a cada verificação (723 linhas contra 180.000 na simulação de 30 dias, C7). A oferta corrente é a que tem `substituida_em` vazio.

| Coluna | Tipo | Significado |
| --- | --- | --- |
| `id` | INTEGER, chave primária | Identificador |
| `anuncio_id` | INTEGER, obrigatória | Anúncio dono. Apagar o anúncio apaga as ofertas |
| `verificacao_id` | INTEGER | Verificação em que este estado nasceu. Vira `NULL` se a verificação for podada |
| `vigente_desde` | TEXT, obrigatória | Quando este estado foi visto pela primeira vez |
| `visto_ate` | TEXT, obrigatória | Última observação deste mesmo estado. Cresce a cada verificação em que nada mudou. Nunca é menor que `vigente_desde` |
| `substituida_em` | TEXT | Quando um estado novo a substituiu. `NULL` marca a oferta corrente; um índice único parcial garante no máximo uma corrente por anúncio |
| `finalidade` | TEXT | `venda` ou `aluguel` (D32: vem do `listingCategoryId`; venda e aluguel no mesmo item são dois anúncios, não existe `ambas`). `NULL` se a categoria for desconhecida |
| `preco_venda_cent` | INTEGER | Preço de venda em centavos. `NULL` se não é venda |
| `preco_aluguel_cent` | INTEGER | Aluguel mensal em centavos. `NULL` se não é aluguel |
| `condominio_cent` | INTEGER | Condomínio em centavos. `0` (isento) é diferente de `NULL` (não informado) |
| `iptu_cent` | INTEGER | IPTU em centavos. Mesma regra: `0` é diferente de `NULL` |
| `total_mensal_cent` | INTEGER, gerada | Aluguel + condomínio + IPTU, calculada pelo banco e só para aluguel. Custo ausente conta como 0, então é um limite inferior |
| `total_completo` | INTEGER, gerada | 1 se condomínio e IPTU foram informados, 0 se algum falta. Diz se o total mensal é confiável. `NULL` para venda |
| `preco_anterior_fonte_cent` | INTEGER | Valor anterior do preço principal, informado pela própria fonte (`oldPrice` da OLX) |
| `tipo_imovel_id` | INTEGER | Tipo do imóvel (chave estrangeira para `tipo_imovel`). O texto original da fonte, como `Venda - Apartamentos`, não é coluna: a spec o emite como `tipo_imovel_bruto` e o `repo.py` o grava em `atributos_json` (D39) |
| `area_m2` | REAL | Área em metros quadrados |
| `quartos` | INTEGER | Número de quartos |
| `banheiros` | INTEGER | Número de banheiros |
| `vagas` | INTEGER | Vagas de garagem |
| `uf` | TEXT | Estado: duas letras maiúsculas (`GLOB`) |
| `cidade` | TEXT | Município. O filtro de cidade (D20) usa esta coluna |
| `bairro` | TEXT | Bairro. O filtro de bairro (D20) usa esta coluna |
| `localizacao_texto` | TEXT | Texto de localização como a fonte entrega, para exibição |
| `destaque_fonte` | INTEGER 0/1, obrigatória | Anúncio em destaque na fonte (`isFeatured`). Destaque não é novidade |
| `destaque_imobiliario` | INTEGER 0/1, obrigatória | Destaque imobiliário (`hasRealEstateHighlight`) |
| `fixado_topo` | INTEGER 0/1, obrigatória | Fixado no topo da lista (`fixedOnTop`) |
| `profissional` | INTEGER 0/1 | 1 se o anunciante é profissional |
| `anunciado_em` | TEXT | Data que a fonte informa para o anúncio. O nome é genérico de propósito (D40); o significado depende da fonte: na OLX é a data da **última renovação**, não a da publicação |
| `atributos_json` | TEXT | Atributos extras que não têm coluna própria, como `tipo_imovel_bruto` (texto original do tipo na fonte, D39). Fora da chave de estado |
| `chave_estado` | TEXT, obrigatória | JSON canônico de todos os campos acima, menos as flags de destaque. Se a chave muda, nasce uma oferta nova |

Pontos de projeto:

- As **flags de destaque ficam fora** da chave de estado porque oscilam: se entrassem, cada piscada geraria um estado novo e poluiria o histórico de preço.
- Os `CHECK` finais amarram a finalidade aos preços: preço de venda exige finalidade `venda`, preço de aluguel exige `aluguel`. O `COALESCE` existe porque um `CHECK` com `NULL` passaria em silêncio.

### 4.6 `presenca`

O anúncio já apareceu neste monitoramento. Define a lista do monitoramento, a novidade e o "visto por último". Tabela `WITHOUT ROWID` (a chave primária é o próprio armazenamento).

| Coluna | Tipo | Significado |
| --- | --- | --- |
| `monitoramento_id` | INTEGER, obrigatória, parte da chave | Monitoramento |
| `anuncio_id` | INTEGER, obrigatória, parte da chave | Anúncio |
| `primeira_vez` | TEXT, obrigatória | Primeira vez que **este monitoramento** viu o anúncio. A novidade é "não havia linha em `presenca`" |
| `ultima_vez` | TEXT, obrigatória | Última vez que este monitoramento o viu |
| `primeira_verificacao_id` | INTEGER | Verificação em que apareceu pela primeira vez. Vira `NULL` se podada |
| `ultima_verificacao_id` | INTEGER, obrigatória | Última verificação que o viu. **Sem chave estrangeira** de propósito: a presença sobrevive se `verificacao` for podada. A consulta de sumiço usa só a ordem dos ids |
| `ultima_oferta_id` | INTEGER | O estado que **este monitoramento** viu por último. É a base da queda de preço: cada monitoramento compara contra o que ele mesmo viu, então a queda que outro monitoramento gravou antes não se perde |

### 4.7 `marca_anuncio`

Favorito e exclusão, por monitoramento (I9). A linha só existe se houver marcação. Também `WITHOUT ROWID`.

| Coluna | Tipo | Significado |
| --- | --- | --- |
| `monitoramento_id` | INTEGER, obrigatória, parte da chave | Monitoramento |
| `anuncio_id` | INTEGER, obrigatória, parte da chave | Anúncio |
| `favorito` | INTEGER 0/1, obrigatória | 1 se marcado como favorito |
| `favorito_em` | TEXT | Quando foi favoritado. Obrigatória se `favorito = 1` |
| `excluido` | INTEGER 0/1, obrigatória | 1 se excluído da lista |
| `excluido_em` | TEXT | Quando foi excluído. Obrigatória se `excluido = 1` |
| `motivo_exclusao` | TEXT | `encerrado`: o anúncio saiu do ar; a exclusão se desfaz sozinha se ele sumir e voltar. `descartado`: "não me interessa"; nunca se desfaz sozinha (C5). Obrigatório se `excluido = 1` |

### 4.8 `evento`

Registro durável de novidade, queda de preço e reaparecimento. Alimenta a lista de novidades, o contador de não vistos e a fila de push.

| Coluna | Tipo | Significado |
| --- | --- | --- |
| `id` | INTEGER, chave primária | Identificador |
| `monitoramento_id` | INTEGER, obrigatória | Monitoramento que recebeu o evento |
| `verificacao_id` | INTEGER, obrigatória | Verificação que o gerou |
| `anuncio_id` | INTEGER, obrigatória | Anúncio do evento |
| `tipo` | TEXT, obrigatória | `novo`, `queda_preco` ou `reaparecido` |
| `dados_json` | TEXT | Detalhe do evento, como `{"campo":"preco_aluguel","de_cent":...,"para_cent":...}` |
| `criado_em` | TEXT, obrigatória | Quando o evento nasceu |
| `vista_em` | TEXT | Quando o usuário viu. `NULL` = não visto; é o que o contador de não vistos conta |
| `notificado_em` | TEXT | Quando o push foi enviado. `NULL` = pendente na fila |

Restrição `UNIQUE (verificacao_id, anuncio_id, tipo)`: reexecutar a gravação de uma verificação não duplica eventos.

### 4.9 `push_assinatura`

Um dispositivo inscrito para notificação Web Push. Uso pessoal: não há usuário; o liga e desliga é por monitoramento (`monitoramento.notificar`).

| Coluna | Tipo | Significado |
| --- | --- | --- |
| `id` | INTEGER, chave primária | Identificador |
| `endpoint` | TEXT, obrigatória, única | Endereço do serviço de push do navegador para este dispositivo |
| `chave_p256dh` | TEXT, obrigatória | Chave pública do dispositivo, usada para cifrar a mensagem |
| `chave_auth` | TEXT, obrigatória | Segredo de autenticação do dispositivo |
| `user_agent` | TEXT | Navegador e sistema, para o usuário reconhecer o dispositivo |
| `ativa` | INTEGER 0/1, obrigatória, padrão 1 | 0 se a assinatura foi desativada |
| `falhas_consecutivas` | INTEGER, obrigatória | Falhas de envio seguidas. Resposta 404 ou 410 do serviço de push desativa a assinatura |
| `criada_em` | TEXT, obrigatória | Quando o dispositivo se inscreveu |
| `ultimo_envio_ok_em` | TEXT | Último envio bem-sucedido |

### 4.10 `vertical`

Catálogo de assuntos (hoje só `imoveis`). É um espelho do arquivo de schema da vertical: o arquivo continua sendo a fonte de verdade, e a plataforma sincroniza a linha na subida do servidor (`sincronizar_catalogo`).

| Coluna | Tipo | Significado |
| --- | --- | --- |
| `id` | INTEGER, chave primária | Identificador. `monitoramento` e `fonte` apontam para ele |
| `slug` | TEXT, obrigatória, única | Nome curto, só `a-z`, `0-9` e `-`, como `imoveis` |
| `nome` | TEXT, obrigatória | Nome para exibição |
| `schema_versao` | INTEGER, obrigatória | Versão do schema de campos da vertical (maior ou igual a 1) |
| `schema_hash` | TEXT, obrigatória | SHA-256 (64 caracteres hexadecimais minúsculos) do arquivo de schema. Se mudar, a linha é atualizada |
| `criado_em`, `atualizado_em` | TEXT, obrigatórias | Datas em UTC |

### 4.11 `dominio`

> **Nota (2026-12-07):** o disjuntor é **por fonte** (S2-4, D35, tabela `fonte_saude`); só o espaçamento é por domínio.

Um site (host). O espaçamento entre requisições e o disjuntor de requisição são **por domínio**, e várias fontes podem dividir um (por exemplo, dois portais do mesmo grupo). Esta tabela absorve o `domain_pacing` do S2.

| Coluna | Tipo | Significado |
| --- | --- | --- |
| `id` | INTEGER, chave primária | Identificador |
| `host` | TEXT, obrigatória, única | Domínio em minúsculas, como `www.olx.com.br`. O `CHECK` recusa maiúscula, `..`, ponto no começo ou no fim |
| `multiplicador` | REAL, obrigatória, padrão 1.0 | Fator aplicado ao atraso base (7 s mais 0 a 4 s de variação). Dobra após 429 ou 403, sobe 1,5 vez após resposta lenta ou erro 5xx, e cai 0,8 vez após 2 sucessos seguidos. Precisa ser maior que 0 |
| `proxima_em` | TEXT | Hora a partir da qual a próxima requisição pode sair. Guardar isto evita esquecer o `Retry-After` se o servidor reiniciar logo depois de um 429 |
| `sequencia_ok` | INTEGER, obrigatória | Sucessos seguidos, para decidir quando o multiplicador pode cair |
| `atualizado_em` | TEXT, obrigatória | Última escrita |

### 4.12 `fonte`

Um portal raspado por uma spec (como `olx-imoveis`). Muda só quando a spec muda; o que muda a cada execução fica em `fonte_saude`.

| Coluna | Tipo | Significado |
| --- | --- | --- |
| `id` | INTEGER, chave primária | Identificador. `anuncio` aponta para ele |
| `slug` | TEXT, obrigatória, única | Nome curto da fonte, como `olx-imoveis` |
| `vertical_id` | INTEGER, obrigatória | Assunto da fonte. Vem daqui a vertical de cada anúncio |
| `dominio_id` | INTEGER, obrigatória | Domínio acessado (e, portanto, o ritmo de requisições) |
| `nome` | TEXT, obrigatória | Nome para exibição |
| `url_base` | TEXT, obrigatória | Endereço base. O `CHECK` exige `http://` ou `https://` seguido de pelo menos um caractere |
| `spec_arquivo` | TEXT, obrigatória | Caminho do YAML da fonte, **relativo** à pasta de specs. O `CHECK` recusa caminho absoluto (`/...` ou `C:...`), para não depender da máquina |
| `spec_hash` | TEXT, obrigatória | SHA-256 (64 hexadecimais minúsculos) do YAML. Se mudar, a plataforma atualiza a linha e `atualizado_em` |
| `robots_policy` | TEXT, obrigatória, padrão `strict` | `strict` ou `ignore` (M14, D17) |
| `spec_verificada_em` | TEXT | Data `AAAA-MM-DD` do `last_verified` da spec. É data de calendário, não instante |
| `ativa` | INTEGER 0/1, obrigatória, padrão 1 | 0 desativa a fonte sem apagar os anúncios dela (a FK de `anuncio` impede apagar uma fonte com anúncios) |
| `criado_em`, `atualizado_em` | TEXT, obrigatórias | Datas em UTC |

### 4.13 `fonte_saude`

Estado do disjuntor de cada fonte. Sobrevive a reinício do servidor, para que um bloqueio da OLX não seja esquecido. Substitui o `source_health` do S2 e o `fonte_estado` do S4.

| Coluna | Tipo | Significado |
| --- | --- | --- |
| `fonte_id` | INTEGER, chave primária | Fonte. Apagar a fonte apaga a linha |
| `estado` | TEXT, obrigatória, padrão `fechado` | `fechado`: funciona normalmente. `aberto`: pausada, as execuções viram `pulada`. `meio_aberto`: a pausa acabou e uma única sonda testa a fonte |
| `falhas_json` | TEXT, obrigatória, padrão `{}` | Objeto JSON com as falhas seguidas por tipo, como `{"blocked": 1}`. Cada tipo tem o seu limite (403: 2, 429: 3, rede: 5). O `CHECK` exige que seja objeto |
| `aberturas` | INTEGER, obrigatória | Quantas vezes o disjuntor abriu em sequência. Define a pausa: 30 min, dobrando até 6 h |
| `aberto_ate` | TEXT | Até quando a pausa vale. Obrigatória quando `estado = 'aberto'` (`CHECK`) |
| `ultimo_tipo` | TEXT | Tipo do último resultado, um dos 9 valores do `Kind` do S2 (`ok`, `network`, `rate_limited`, `blocked`, `server_error`, `client_error`, `unexpected_redirect`, `payload_missing`, `layout_broken`) |
| `ultimo_ok_em` | TEXT | Último sucesso. Se a sonda der certo, o disjuntor fecha e `aberturas` volta a 0 |
| `ultima_falha_em` | TEXT | Última falha |
| `atualizado_em` | TEXT, obrigatória | Última escrita nesta linha |

Os nomes dos tipos de falha ficam em inglês porque são os valores do `StrEnum` `Kind` do S2; um teste compara o `CHECK` com o enum.

### 4.14 `requisicao_log`

Uma linha por requisição feita. Serve para calibrar os valores do espaçamento e do disjuntor. Retenção de 30 dias; é a única tabela de saúde que é podada. O domínio não é guardado aqui: vem de `fonte.dominio_id`.

| Coluna | Tipo | Significado |
| --- | --- | --- |
| `id` | INTEGER, chave primária | Identificador |
| `em` | TEXT, obrigatória | Quando a requisição foi feita |
| `fonte_id` | INTEGER, obrigatória | Fonte da requisição. Apagar a fonte apaga o log |
| `status_http` | INTEGER | Código HTTP, entre 100 e 599. `NULL` se não houve resposta (erro de rede ou tempo esgotado) |
| `tipo` | TEXT, obrigatória | Classificação do resultado, um dos 9 valores do `Kind` do S2 |
| `duracao_ms` | INTEGER | Tempo da resposta, em milissegundos. Com pelo menos 50 amostras calibra o limite de lentidão (3 vezes o p95, no mínimo 8 s) |
| `bytes` | INTEGER | Tamanho da resposta |
| `tentativa` | INTEGER, obrigatória | Número da tentativa para esta página (1 é a primeira) |
| `espera_s` | REAL | Segundos esperados antes desta requisição, por causa do espaçamento |
| `multiplicador` | REAL | Valor do multiplicador de espaçamento naquele momento |

### 4.15 `tipo_imovel`

Lookup do tipo do imóvel, da vertical imóveis (D37). Semeado na migração com `apartamento`, `casa`, `terreno`, `comercial` e `outro`. Crescer é um `INSERT` numa migração, sem recriar tabela.

| Coluna | Tipo | Significado |
| --- | --- | --- |
| `id` | INTEGER, chave primária | Identificador. `oferta.tipo_imovel_id` aponta para ele |
| `slug` | TEXT, obrigatória, única | Nome curto, como `apartamento` |
| `nome` | TEXT, obrigatória | Nome para exibição |

O mapa "texto da fonte → tipo" mora na spec da fonte (`enum`, `enum_default`, `raw_field`). Texto que não casa vira `outro` e é contado no relatório; item sem tipo fica `NULL`, sem chute.

### 4.16 `monitoramento_fonte`

Fontes escolhidas por monitoramento (I10). **Sem linhas = todas as fontes da vertical do monitoramento.** Tabela `WITHOUT ROWID`.

| Coluna | Tipo | Significado |
| --- | --- | --- |
| `monitoramento_id` | INTEGER, obrigatória, parte da chave | Monitoramento. Apagar o monitoramento apaga as linhas |
| `fonte_id` | INTEGER, obrigatória, parte da chave | Fonte escolhida |

**Gatilhos (D38).** O SQLite não tem `CHECK` entre tabelas, então quatro gatilhos garantem que o monitoramento só use fontes da **própria vertical**: um barra o `INSERT`, outro o `UPDATE` da linha, e dois barram a troca de `vertical_id` em `fonte` ou em `monitoramento` quando já existe ligação. A mensagem do erro diz "fonte de outra vertical".

## 5. Regras que o banco não garante sozinho

- **Status `ok` da verificação.** `verificacao` é por monitoramento, não por fonte. Se um monitoramento tiver mais de uma fonte, o status só pode ser `ok` quando **todas** as fontes terminaram bem; senão os anúncios da fonte que falhou seriam dados como sumidos (S2-6). Com uma fonte no MVP isso não aparece, mas a regra vale desde já.
- **`oferta.anunciado_em`** tem nome genérico (D40). Na OLX guarda a data da última renovação; quem consome o campo não deve assumir que é a data de publicação.
- **`idx_oferta_corrente_local`** é candidato a remoção se a busca avulsa não for gravada (nota do S3). O mesmo vale para `idx_oferta_corrente_tipo`, que indexa só 5 valores.
- **Sincronização do catálogo.** O banco é espelho: se o arquivo da spec mudar, o hash muda e `sincronizar_catalogo` atualiza a linha. Fonte fora do catálogo faz `registrar_verificacao` falhar.
