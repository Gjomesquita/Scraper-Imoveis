> **Nota (2026-12-11):** o filtro `finalidade IN (:finalidade, 'ambas')` da seção 2.7 e as confirmações C2 e C14 estão superados por D32 e D36; a chave de estado e o mapeamento seguem D99 e D100; o sumiço segue D98. Ver `docs/decisoes/`.

# Estudo S3 — Modelo de dados de imóveis em SQLite

> **Nota de 2026-12-05:** o DDL deste estudo foi revisado pela D37 (ver `06-ddl-tipado-d37.md` e `ddl-v2/`): catálogo de vertical e fonte, tipagem mais forte, finalidade sem `ambas` (D32). Este texto fica como registro do estudo.

Data: 2026-12-04. Escopo: DDL, regras de domínio, finalidade mista, identidade e dedupe, comparação com o Busca-rodas, migrações, concorrência, tamanho e retenção. Sem nenhuma requisição à OLX ou a outro site: só leitura de `00-decisoes.md`, `prd.md`, `poc2/`, fixtures locais e do Busca-rodas.

Legenda: **[V]** verificado (por script, fixture ou código lido nesta sessão); **[NV]** não verificado; **[CONFIRMAR]** decisão recomendada que precisa do aval do usuário.

Artefatos (todos no scratchpad, fora do repositório do projeto):

- `(pasta temporária, não versionada)/0001_inicial.sql` — o DDL (reproduzido na seção 1)
- `(pasta temporária, não versionada)/repo.py` — implementação de referência das regras (pseudocódigo testado) e runner de migrações
- `(pasta temporária, não versionada)/verificar.py` — script de verificação (98 verificações)
- `(pasta temporária, não versionada)/saida_verificacao.txt` — saída completa da última execução (reproduzida na seção 8)

Ambiente de teste: Python 3.11.15, SQLite 3.53.1 [V]. O DDL usa tabelas `STRICT` (SQLite 3.37 ou mais novo), colunas geradas (3.31), índices parciais e `LAG` (3.25). Versão mínima recomendada: **3.37** [CONFIRMAR]. A versão do SQLite do Docker (`python:3.9` do Busca-rodas) e a do mini-servidor não foram verificadas [NV]; basta checar `sqlite3.sqlite_version` no boot e recusar subir abaixo de 3.37.

## Resumo executivo

1. O modelo é **global por anúncio, escopado por monitoramento só no que é do usuário**: `anuncio` (identidade `fonte + listId`) e `oferta` (estado versionado) são globais; `presenca`, `marca_anuncio` e `evento` são por monitoramento.
2. `oferta` **nasce deduplicada**: uma linha por período em que o estado fica igual, não uma linha por verificação. É o desenho que a PR #10 do Busca-rodas busca depois de medir 96,8% de linhas redundantes; aqui entra desde o início, sem migração. Simulação: 30 dias, 720 verificações, 250 anúncios: 723 linhas de `oferta` contra 180.000 sem deduplicação [V].
3. **Preço (D19)**: dinheiro em centavos inteiros; `preco_venda_cent` e `preco_aluguel_cent`; `condominio_cent` e `iptu_cent` separados (`0` ≠ `NULL`, testado); `total_mensal_cent` é coluna **gerada** só a partir do aluguel, então a regra da D19 vale no banco e não depende do código.
4. **Queda de preço** compara só `preco_venda` e `preco_aluguel`, com tolerância de R$ 1,00; condomínio e IPTU nunca geram alerta (ficam no histórico). A base da comparação é a última oferta que **aquele monitoramento** viu.
5. **Finalidade mista**: o modelo de dois campos representa o caso com `finalidade = 'ambas'`. **Mas a OLX não entrega o segundo preço em campo estruturado** [V]: no anúncio real da PoC-2 (listId 1558336549) a venda de R$ 2.000.000 só existe no título, que a D18 proíbe usar. Esse padrão de título aparece em 19 de 310 anúncios (6,1%) das saídas da PoC-2. Resultado prático: cada um entra só pela finalidade do prefixo (14 como aluguel, 5 como venda). Detalhes e opções na seção 3.
6. **Novidade** = primeira presença do anúncio naquele monitoramento. **Baseline por monitoramento**: as execuções até a primeira `ok` povoam a base sem gerar novidade (evita 50 notificações no primeiro run de cada monitoramento novo).
7. **Exclusão** ganha um motivo: `encerrado` (reaparece se o anúncio sumiu e voltou) e `descartado` (nunca reaparece). Na regra do Busca-rodas, excluir um anúncio ainda listado seria desfeito na verificação seguinte; o teste mostra a correção.
8. **Migrações**: arquivos `NNNN_nome.sql`, tabela `schema_version` com checksum, cada migração atômica (DDL é transacional no SQLite, testado), backup `VACUUM INTO` antes de migrar banco com dados, recusa de downgrade.
9. **Concorrência**: WAL, um escritor por vez (`BEGIN IMMEDIATE` + `busy_timeout`), leitores em conexões curtas `query_only`; rede fora da transação (a escrita de uma verificação de 250 anúncios levou ~45 ms) [V].
10. **Tamanho**: ~10 MiB/ano para 1 monitoramento de 250 anúncios a cada hora (extrapolação linear de 30 dias simulados) [V simulação, NV com dados reais de churn da OLX].

## 1. DDL completo

Validado: aplicado com o runner em banco novo; `integrity_check` = ok, `foreign_key_check` vazio, 9 tabelas e 13 índices criados [V]. Convenções: datas em UTC com `Z`; dinheiro em centavos; JSON em `TEXT` com `CHECK (json_valid(...))`; `STRICT`.

```sql
-- 0001_inicial.sql  (S3: modelo de dados de imoveis em SQLite)
-- Convencoes:
--   * datas: TEXT ISO-8601 em UTC com sufixo Z ('2026-12-04T10:00:00Z'); ordem lexicografica = cronologica
--   * dinheiro: INTEGER em centavos (colunas *_cent). Evita float na igualdade (chave de estado) e na soma
--   * booleanos: INTEGER 0/1 com CHECK
--   * STRICT (SQLite >= 3.37): tipo errado vira erro, nao coercao silenciosa
--   * JSON: TEXT com CHECK (json_valid(...))
-- A tabela schema_version e criada pelo runner antes desta migracao (CREATE TABLE IF NOT EXISTS),
-- e repetida aqui so para documentacao.

CREATE TABLE IF NOT EXISTS schema_version (
    versao      INTEGER PRIMARY KEY,
    nome        TEXT NOT NULL,
    checksum    TEXT NOT NULL,          -- sha256 do arquivo; detecta migracao ja aplicada editada
    aplicado_em TEXT NOT NULL
) STRICT;

-- ---------------------------------------------------------------------------------------------
-- Monitoramento: busca salva. Parametros de busca ficam em JSON validado pelo Pydantic da vertical
-- (substitui monitoramento_parametro do Busca-rodas: marca/modelo/ano_min/ano_max).
-- ---------------------------------------------------------------------------------------------
CREATE TABLE monitoramento (
    id                  INTEGER PRIMARY KEY,
    vertical            TEXT NOT NULL,                          -- 'imoveis'
    titulo              TEXT NOT NULL CHECK (length(trim(titulo)) > 0),
    estado              TEXT NOT NULL DEFAULT 'ativo' CHECK (estado IN ('ativo','pausado','arquivado')),
    frequencia          TEXT NOT NULL,                          -- preset ('30m','1h',...,'diario'); validado na aplicacao
    hora_diario         TEXT CHECK (hora_diario IS NULL OR hora_diario GLOB '[0-2][0-9]:[0-5][0-9]'),
    notificar           INTEGER NOT NULL DEFAULT 1 CHECK (notificar IN (0,1)),
    parametros_json     TEXT NOT NULL CHECK (json_valid(parametros_json) AND json_type(parametros_json) = 'object'),
    parametros_versao   INTEGER NOT NULL DEFAULT 1,             -- versao do schema do JSON (migra-se em codigo)
    fontes_json         TEXT CHECK (fontes_json IS NULL OR (json_valid(fontes_json) AND json_type(fontes_json) = 'array')),
                                                                -- NULL = todas as fontes da vertical (I10)
    opcoes_json         TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(opcoes_json) AND json_type(opcoes_json) = 'object'),
                                                                -- ex.: {"queda_min_cent":100,"sumico_apos":3}
    referencia_cidade   TEXT,                                   -- I11: cidade de referencia p/ distancia
    referencia_uf       TEXT CHECK (referencia_uf IS NULL OR length(referencia_uf) = 2),
    ultima_execucao_em  TEXT,
    ultima_falha_em     TEXT,
    ultima_falha_msg    TEXT,
    criado_em           TEXT NOT NULL,
    atualizado_em       TEXT NOT NULL,
    CHECK (frequencia <> 'diario' OR hora_diario IS NOT NULL)
) STRICT;

-- ---------------------------------------------------------------------------------------------
-- Verificacao: uma execucao (busca + persistencia) de um monitoramento.
-- status: ok = todas as paginas previstas buscadas e sem bloqueio (so ela conta p/ "sumiu");
--         parcial = parou antes (max_pages, erro numa pagina); falha = nada utilizavel.
-- baseline = 1 nas execucoes ate a primeira 'ok' do monitoramento: povoam a base sem gerar novidade.
-- ---------------------------------------------------------------------------------------------
CREATE TABLE verificacao (
    id                INTEGER PRIMARY KEY,
    monitoramento_id  INTEGER NOT NULL REFERENCES monitoramento(id) ON DELETE CASCADE,
    origem            TEXT NOT NULL DEFAULT 'agendada' CHECK (origem IN ('agendada','manual')),
    status            TEXT NOT NULL CHECK (status IN ('ok','parcial','falha')),
    baseline          INTEGER NOT NULL DEFAULT 0 CHECK (baseline IN (0,1)),
    iniciada_em       TEXT NOT NULL,
    finalizada_em     TEXT,
    paginas           INTEGER NOT NULL DEFAULT 0,
    itens_brutos      INTEGER NOT NULL DEFAULT 0,
    itens_validos     INTEGER NOT NULL DEFAULT 0,               -- depois de descartar publicidade etc.
    itens_filtrados   INTEGER NOT NULL DEFAULT 0,               -- descartados pelo filtro pos-extracao (D20)
    novos             INTEGER NOT NULL DEFAULT 0,
    quedas            INTEGER NOT NULL DEFAULT 0,
    reaparecidos      INTEGER NOT NULL DEFAULT 0,
    estatisticas_json TEXT CHECK (estatisticas_json IS NULL OR json_valid(estatisticas_json)),
    erro              TEXT
) STRICT;
-- consulta: ultima verificacao ok / contagem de ok apos id X (sumico) / listagem do historico
CREATE INDEX idx_verificacao_mon ON verificacao(monitoramento_id, id DESC);

-- ---------------------------------------------------------------------------------------------
-- Anuncio: identidade estavel pela fonte. fonte_id e TEXT (listId da OLX, mas nao assume numerico).
-- link NAO e identidade: pode mudar (slug do titulo) e e atualizado no lugar.
-- Sem favorito/excluido globais (legado do Busca-rodas): marcacoes so em marca_anuncio.
-- ---------------------------------------------------------------------------------------------
CREATE TABLE anuncio (
    id                  INTEGER PRIMARY KEY,
    fonte               TEXT NOT NULL,                          -- 'olx-imoveis'
    fonte_id            TEXT NOT NULL,                          -- listId
    vertical            TEXT NOT NULL,
    link                TEXT NOT NULL,
    titulo              TEXT NOT NULL,                          -- so exibicao (D18: nunca fonte de dado)
    imagem              TEXT,
    chave_similaridade  TEXT,                                   -- RESERVADO p/ dedupe entre fontes; nao usado no MVP
    primeira_vez        TEXT NOT NULL,
    ultimo_visto        TEXT NOT NULL,
    UNIQUE (fonte, fonte_id)                                    -- identidade; atende o upsert por item
) STRICT;
-- retencao: "anuncios nao vistos ha > N dias"
CREATE INDEX idx_anuncio_ultimo_visto ON anuncio(ultimo_visto);

-- ---------------------------------------------------------------------------------------------
-- Oferta: ESTADO versionado do anuncio (global, nao por monitoramento). Uma linha por periodo em que
-- o estado ficou igual; so ha linha nova quando a chave de estado muda (nasce deduplicada).
-- Corrente = substituida_em IS NULL (no maximo uma por anuncio, garantido por indice unico parcial).
-- Flags de destaque NAO entram na chave: refletem a ultima observacao do periodo.
-- ---------------------------------------------------------------------------------------------
CREATE TABLE oferta (
    id                        INTEGER PRIMARY KEY,
    anuncio_id                INTEGER NOT NULL REFERENCES anuncio(id) ON DELETE CASCADE,
    verificacao_id            INTEGER REFERENCES verificacao(id) ON DELETE SET NULL, -- onde o estado nasceu
    vigente_desde             TEXT NOT NULL,
    visto_ate                 TEXT NOT NULL,                    -- ultima observacao deste estado
    substituida_em            TEXT,                             -- NULL = corrente
    -- finalidade e preco (D19): dois campos de valor; 'ambas' so quando os DOIS vierem estruturados (D18)
    finalidade                TEXT CHECK (finalidade IN ('venda','aluguel','ambas')),
    preco_venda_cent          INTEGER CHECK (preco_venda_cent   IS NULL OR preco_venda_cent   >= 0),
    preco_aluguel_cent        INTEGER CHECK (preco_aluguel_cent IS NULL OR preco_aluguel_cent >= 0),
    condominio_cent           INTEGER CHECK (condominio_cent    IS NULL OR condominio_cent    >= 0), -- 0 <> NULL
    iptu_cent                 INTEGER CHECK (iptu_cent          IS NULL OR iptu_cent          >= 0),
    -- total so para aluguel; custo ausente conta 0 (limite inferior; ver total_completo)
    total_mensal_cent         INTEGER GENERATED ALWAYS AS (
        CASE WHEN preco_aluguel_cent IS NOT NULL
             THEN preco_aluguel_cent + COALESCE(condominio_cent, 0) + COALESCE(iptu_cent, 0) END) STORED,
    total_completo            INTEGER GENERATED ALWAYS AS (
        CASE WHEN preco_aluguel_cent IS NOT NULL
             THEN (condominio_cent IS NOT NULL AND iptu_cent IS NOT NULL) END) STORED,
    preco_anterior_fonte_cent INTEGER CHECK (preco_anterior_fonte_cent IS NULL OR preco_anterior_fonte_cent >= 0),
                                                                -- oldPrice informado pela fonte (valor anterior do preco principal)
    -- atributos (D18: so campos estruturados)
    tipo_imovel               TEXT,
    area_m2                   REAL CHECK (area_m2 IS NULL OR area_m2 >= 0),
    quartos                   INTEGER CHECK (quartos   IS NULL OR quartos   >= 0),
    banheiros                 INTEGER CHECK (banheiros IS NULL OR banheiros >= 0),
    vagas                     INTEGER CHECK (vagas     IS NULL OR vagas     >= 0),
    -- localizacao estruturada (D20 filtra por estes campos)
    uf                        TEXT CHECK (uf IS NULL OR length(uf) = 2),
    cidade                    TEXT,
    bairro                    TEXT,
    localizacao_texto         TEXT,
    -- flags da fonte (ultima observacao); destaque nao e novidade
    destaque_fonte            INTEGER NOT NULL DEFAULT 0 CHECK (destaque_fonte IN (0,1)),        -- isFeatured
    destaque_imobiliario      INTEGER NOT NULL DEFAULT 0 CHECK (destaque_imobiliario IN (0,1)),  -- hasRealEstateHighlight
    fixado_topo               INTEGER NOT NULL DEFAULT 0 CHECK (fixado_topo IN (0,1)),           -- fixedOnTop
    profissional              INTEGER CHECK (profissional IS NULL OR profissional IN (0,1)),
    anunciado_em              TEXT,
    atributos_json            TEXT CHECK (atributos_json IS NULL OR json_valid(atributos_json)),   -- extras sem coluna
    chave_estado              TEXT NOT NULL,                    -- JSON canonico dos campos acima (sem flags)
    -- finalidade coerente com os precos. COALESCE: CHECK com NULL passaria silenciosamente
    CHECK (preco_venda_cent   IS NULL OR COALESCE(finalidade IN ('venda','ambas'),   0)),
    CHECK (preco_aluguel_cent IS NULL OR COALESCE(finalidade IN ('aluguel','ambas'), 0)),
    CHECK (finalidade IS NOT 'ambas' OR (preco_venda_cent IS NOT NULL AND preco_aluguel_cent IS NOT NULL)),
    CHECK (visto_ate >= vigente_desde),
    CHECK (substituida_em IS NULL OR substituida_em >= vigente_desde)
) STRICT;
-- no maximo UMA oferta corrente por anuncio; tambem e o indice do JOIN da listagem (anuncio -> corrente)
CREATE UNIQUE INDEX ux_oferta_corrente ON oferta(anuncio_id) WHERE substituida_em IS NULL;
-- historico de preco de um anuncio
CREATE INDEX idx_oferta_historico ON oferta(anuncio_id, vigente_desde, id);
-- filtros da listagem por faixa de total mensal (aluguel) so sobre o estado corrente
CREATE INDEX idx_oferta_corrente_total ON oferta(total_mensal_cent)
    WHERE substituida_em IS NULL AND total_mensal_cent IS NOT NULL;
-- filtro local por cidade/bairro (D20) em listagens sem escopo de monitoramento (busca avulsa/exportacao)
CREATE INDEX idx_oferta_corrente_local ON oferta(uf, cidade, bairro) WHERE substituida_em IS NULL;

-- ---------------------------------------------------------------------------------------------
-- Presenca: o anuncio ja apareceu neste monitoramento. Define a lista, a novidade e o "visto por ultimo".
-- ultima_oferta_id = estado que ESTE monitoramento viu por ultimo: base da deteccao de queda de preco
-- (cada monitoramento recebe a sua queda, mesmo que outro tenha visto a mudanca antes).
-- ---------------------------------------------------------------------------------------------
CREATE TABLE presenca (
    monitoramento_id       INTEGER NOT NULL REFERENCES monitoramento(id) ON DELETE CASCADE,
    anuncio_id             INTEGER NOT NULL REFERENCES anuncio(id) ON DELETE CASCADE,
    primeira_vez           TEXT NOT NULL,
    ultima_vez             TEXT NOT NULL,
    primeira_verificacao_id INTEGER REFERENCES verificacao(id) ON DELETE SET NULL,
    ultima_verificacao_id  INTEGER NOT NULL,                    -- sem FK: cai na retencao de verificacao sem apagar a presenca
    ultima_oferta_id       INTEGER REFERENCES oferta(id) ON DELETE SET NULL,
    PRIMARY KEY (monitoramento_id, anuncio_id)
) STRICT, WITHOUT ROWID;
-- cascata de anuncio e consulta "em quais monitoramentos esta este anuncio"
CREATE INDEX idx_presenca_anuncio ON presenca(anuncio_id);
-- consulta de sumico/ordenacao por visto por ultimo dentro do monitoramento
CREATE INDEX idx_presenca_ultima ON presenca(monitoramento_id, ultima_verificacao_id);

-- ---------------------------------------------------------------------------------------------
-- Marcacao por monitoramento: favorito e exclusao (I9). Linha so existe se houver marcacao.
-- motivo_exclusao: 'encerrado' (anuncio saiu do ar; DESFAZ ao reaparecer apos ausencia)
--                  'descartado' (nao me interessa; nunca desfaz sozinho)
-- ---------------------------------------------------------------------------------------------
CREATE TABLE marca_anuncio (
    monitoramento_id INTEGER NOT NULL REFERENCES monitoramento(id) ON DELETE CASCADE,
    anuncio_id       INTEGER NOT NULL REFERENCES anuncio(id) ON DELETE CASCADE,
    favorito         INTEGER NOT NULL DEFAULT 0 CHECK (favorito IN (0,1)),
    favorito_em      TEXT,
    excluido         INTEGER NOT NULL DEFAULT 0 CHECK (excluido IN (0,1)),
    excluido_em      TEXT,
    motivo_exclusao  TEXT CHECK (motivo_exclusao IN ('encerrado','descartado')),
    PRIMARY KEY (monitoramento_id, anuncio_id),
    CHECK (favorito = 0 OR favorito_em IS NOT NULL),
    CHECK (excluido = 0 OR (excluido_em IS NOT NULL AND motivo_exclusao IS NOT NULL))
) STRICT, WITHOUT ROWID;
CREATE INDEX idx_marca_anuncio ON marca_anuncio(anuncio_id);
CREATE INDEX idx_marca_favoritos ON marca_anuncio(monitoramento_id) WHERE favorito = 1;

-- ---------------------------------------------------------------------------------------------
-- Evento: novidade, queda de preco, reaparecido. Registro duravel p/ lista de novidades, "vista" e push.
-- (substitui oferta.descobridora + verificacao.vista do Busca-rodas)
-- ---------------------------------------------------------------------------------------------
CREATE TABLE evento (
    id               INTEGER PRIMARY KEY,
    monitoramento_id INTEGER NOT NULL REFERENCES monitoramento(id) ON DELETE CASCADE,
    verificacao_id   INTEGER NOT NULL REFERENCES verificacao(id) ON DELETE CASCADE,
    anuncio_id       INTEGER NOT NULL REFERENCES anuncio(id) ON DELETE CASCADE,
    tipo             TEXT NOT NULL CHECK (tipo IN ('novo','queda_preco','reaparecido')),
    dados_json       TEXT CHECK (dados_json IS NULL OR json_valid(dados_json)),   -- ex. {"campo":"preco_aluguel","de_cent":..,"para_cent":..}
    criado_em        TEXT NOT NULL,
    vista_em         TEXT,
    notificado_em    TEXT,
    UNIQUE (verificacao_id, anuncio_id, tipo)
) STRICT;
-- badge/lista de nao vistos por monitoramento
CREATE INDEX idx_evento_nao_vistos ON evento(monitoramento_id, criado_em DESC) WHERE vista_em IS NULL;
-- fila de notificacao pendente
CREATE INDEX idx_evento_pendentes ON evento(criado_em) WHERE notificado_em IS NULL;
-- cascata de anuncio
CREATE INDEX idx_evento_anuncio ON evento(anuncio_id);

-- ---------------------------------------------------------------------------------------------
-- Assinatura de notificacao: um dispositivo (Web Push). Uso pessoal: sem usuario; o liga/desliga e por
-- monitoramento (monitoramento.notificar). Substitui o subscriptions.json do Busca-rodas.
-- ---------------------------------------------------------------------------------------------
CREATE TABLE push_assinatura (
    id                    INTEGER PRIMARY KEY,
    endpoint              TEXT NOT NULL UNIQUE,
    chave_p256dh          TEXT NOT NULL,
    chave_auth            TEXT NOT NULL,
    user_agent            TEXT,
    ativa                 INTEGER NOT NULL DEFAULT 1 CHECK (ativa IN (0,1)),
    falhas_consecutivas   INTEGER NOT NULL DEFAULT 0,           -- 410/404 do servico push => ativa = 0
    criada_em             TEXT NOT NULL,
    ultimo_envio_ok_em    TEXT
) STRICT;
```

### 1.1 Justificativa das principais escolhas

| Escolha | Por quê |
| --- | --- |
| Dinheiro em centavos `INTEGER` ([CONFIRMAR]) | A chave de estado compara igualdade e a coluna gerada soma; com `REAL`, `2300.0` e `2299.9999999` seriam estados diferentes. O Busca-rodas usa `REAL` e precisou de `round(x, 2)` na comparação (PR #10, §5.1). PRD M10 exige centavos |
| `oferta` global, não por monitoramento | O preço é um fato do anúncio, igual para quem olhar. Por monitoramento fica só o que depende do usuário (lista, marcação, o que ele já viu) |
| `presenca.ultima_oferta_id` | Cada monitoramento compara a queda contra **o que ele viu por último**. Evita que a queda gravada primeiro por M2 se perca para M1 (teste "queda de ANC chega a M1") e dispensa colunas de preço duplicadas em `presenca` |
| `evento` | Substitui `oferta.descobridora` e `verificacao.vista` do Busca-rodas por um registro explícito, sem flags de estado espalhadas, com `vista_em` e `notificado_em` por evento |
| `verificacao.status` e `baseline` | "Sumiu" só pode ser concluído a partir de verificações completas (`ok`); uma `parcial` ou `falha` não prova ausência |
| `presenca.ultima_verificacao_id` sem FK | Mantém a presença mesmo se, no futuro, se podar `verificacao`; a consulta de sumiço usa só a ordem dos ids |
| `marca_anuncio` sem coluna global | Remove o legado `anuncio.favorito/excluido` e o `COALESCE(ma.x, a.x)` das consultas |
| Colunas de destaque fora da chave de estado | `isFeatured` e `hasRealEstateHighlight` oscilam; se entrassem na chave, cada piscada geraria estado novo e histórico de preço poluído |

### 1.2 Índices e as consultas que os justificam

Todos os planos foram conferidos com `EXPLAIN QUERY PLAN` (seção 8); nenhuma consulta crítica varre tabela inteira [V].

| Índice | Consulta que o exige |
| --- | --- |
| `UNIQUE(fonte, fonte_id)` em `anuncio` | Upsert de cada item da verificação |
| `ux_oferta_corrente` (único parcial, `anuncio_id WHERE substituida_em IS NULL`) | Garante uma oferta corrente por anúncio e é o índice do JOIN da lista e da escrita |
| `idx_oferta_historico (anuncio_id, vigente_desde, id)` | Histórico de preço de um anúncio |
| `idx_oferta_corrente_total` (parcial) | Filtro por faixa de total mensal (PRD: busca por valor total) |
| `idx_oferta_corrente_local (uf, cidade, bairro)` (parcial) | Filtro de cidade/bairro (D20) quando a consulta não passa por um monitoramento (busca avulsa, exportação). Dentro de um monitoramento a lista parte da PK de `presenca` e esse índice não é usado; **candidato a remoção** se a busca avulsa não for gravada |
| PK `presenca (monitoramento_id, anuncio_id)` | Novidade (`ja visto?`) e a lista do monitoramento |
| `idx_presenca_anuncio` | Cascata de `anuncio` e "em quais monitoramentos está" |
| `idx_verificacao_mon (monitoramento_id, id DESC)` | Sumiço (contar `ok` depois do id X), gap de reaparecimento, histórico |
| `idx_evento_nao_vistos` (parcial) | Badge e lista de novidades não vistas |
| `idx_evento_pendentes` (parcial) | Fila de push pendente |
| `idx_marca_favoritos` (parcial) | Aba de favoritos; retenção (não apagar favorito) |
| `idx_anuncio_ultimo_visto` | Retenção |

Pontos sem índice, por escolha: não há índice por `area_m2`, `quartos`, `vagas`, `tipo_imovel`. Com milhares de anúncios por monitoramento a lista parte de `presenca` e filtra poucas centenas de linhas; indexar colunas de baixa seletividade só custaria escrita. Reavaliar se uma busca global passar de ~100 mil anúncios [NV].

## 2. Regras de domínio

Todas as regras abaixo foram implementadas em `repo.py` e provadas por `verificar.py` com dados das saídas `poc2/out/*.jsonl` (A = 50 anúncios de aluguel, D = página 2, `poc3_venda_casas`), enriquecidos com os flags e o `oldPrice` do payload bruto das fixtures locais [V].

### 2.1 Chave de estado e escrita da `oferta`

A chave é o JSON canônico de: `finalidade`, `preco_venda_cent`, `preco_aluguel_cent`, `condominio_cent`, `iptu_cent`, `tipo_imovel`, `area_m2`, `quartos`, `banheiros`, `vagas`, `uf`, `cidade`, `bairro`. **Fora da chave**: flags de destaque, `profissional`, `preco_anterior_fonte_cent` (derivado do preço), título, imagem, link.

Escrita, por item, dentro de uma transação `BEGIN IMMEDIATE`: estado igual → `UPDATE visto_ate` e flags; estado diferente → `UPDATE substituida_em` do corrente e **depois** `INSERT` do novo (a ordem importa por causa do índice único parcial). Provado: verificação repetida sem mudança grava 0 linhas em `oferta` e 0 eventos; mudar só link/título/flag de destaque não cria estado [V].

### 2.2 Novidade por monitoramento

Novidade = o par (monitoramento, anúncio) ainda não existe em `presenca`, e a verificação não é `baseline`. Em SQL puro, a verificação equivalente é: item novo se `NOT EXISTS (SELECT 1 FROM presenca WHERE monitoramento_id = :m AND anuncio_id = :a)`; o código faz `SELECT` pela PK e `INSERT`.

Provado [V]: baseline gera 0 novidades; V2 gera exatamente os 10 ids novos de D; um anúncio que já existe no sistema mas é visto pela primeira vez por M2 é novidade **em M2 e não em M1**; M2 tem baseline própria; uma primeira execução `parcial` seguida de uma `ok` ainda é baseline (senão as páginas não buscadas na primeira virariam "novas" na segunda); a terceira execução já gera novidade. Falha (`falha`) nunca é baseline.

Duplicata dentro da mesma verificação conta uma observação só (a última vence). Isso é necessário: no payload real, 2 ids aparecem tanto no fim da página 1 quanto no começo da página 2 (posições 48 e 49 contra 0 e 1, sem nenhum flag de destaque) [V]. A explicação mais provável é a lista ter deslocado entre as duas requisições; os 3 ids em comum citados em `00-decisoes.md` não se reproduzem nas fixtures atuais (são 2).

### 2.3 Reaparecimento de anúncio excluído

Regra recomendada [CONFIRMAR]: a exclusão tem `motivo_exclusao`.

- `descartado` ("não me interessa"): **nunca** é desfeita automaticamente.
- `encerrado` ("saiu do ar"): é desfeita quando o anúncio **volta depois de ter ficado ausente**: existe verificação `ok` do mesmo monitoramento com `id` entre a última vez que o viu e a atual.

```sql
SELECT 1 FROM verificacao
WHERE monitoramento_id = :m AND status = 'ok'
  AND id > :presenca_ultima_verificacao_id AND id < :verificacao_atual
LIMIT 1
```

Por que não a regra do Busca-rodas (desfazer sempre que o link volta, B-014/B-021): lá a exclusão significa "fechado na fonte", mas nada impede o usuário de excluir um anúncio que continua listado. Nesse caso a verificação seguinte desfaria a exclusão, pois o anúncio "voltou" na lista. O teste prova a diferença [V]: E (excluído, nunca saiu da lista) continua excluído; F (excluído, ausente numa verificação `ok`, voltou) reaparece, a exclusão é desfeita e sai o evento `reaparecido`; G (`descartado`) fica excluído mesmo ausente e de volta. Anúncio excluído não gera evento de queda de preço.

### 2.4 Mudança de preço

Regra recomendada [CONFIRMAR]:

| Pergunta | Regra |
| --- | --- |
| Que campo compara? | `preco_aluguel_cent` e `preco_venda_cent` (o preço anunciado). **Não** compara `total_mensal`, `condominio` nem `iptu` |
| Condomínio flutuando gera alerta? | **Não.** Gera estado novo na `oferta` (aparece no histórico como `custos`), sem evento. A fonte reajusta condomínio/IPTU sem o anunciante mexer no preço, e o `total_mensal` do PoC-2 mistura os dois |
| Tolerância | Queda mínima de R$ 1,00 (`opcoes_json.queda_min_cent`, padrão 100). Diferença menor é ruído (provado com R$ 0,50) |
| Altas | Ficam no histórico; só **queda** notifica (igual à D8 da PR #10) |
| Nulo | Se o preço some ou volta, não há comparação nem evento (provado: o aluguel some do payload de um item `ambas` e ele volta a `venda` sem queda) |
| Base | `presenca.ultima_oferta_id`: a oferta que **este monitoramento** viu por último. Provado: ANC teve a queda gravada por M2 às 06h e M1 recebeu a sua queda na verificação seguinte |
| Precedência | `reaparecido` vence `queda_preco` (um push por anúncio) |
| Baseline | Não gera queda |

Ressalva: se o usuário quiser alerta de "total mensal caiu por conta do condomínio", é uma regra a mais, não uma alteração desta [CONFIRMAR].

`oldPrice` (valor anterior informado pela fonte): presente em 15 das 450 linhas das 9 fixtures (duas páginas, venda geral e terrenos, têm conteúdo idêntico, então há repetição) e **sempre maior** que o preço atual [V]. Está na coluna `preco_anterior_fonte_cent`, útil para semear a primeira linha do histórico de um anúncio recém-descoberto. A spec da PoC-2 (`olx-imoveis.yaml`) ainda **não** extrai `oldPrice`, `isFeatured`, `hasRealEstateHighlight` nem `fixedOnTop`; para usar as colunas, a spec precisa de quatro campos novos (o script os leu do payload bruto).

### 2.5 Histórico de preço de um anúncio

```sql
WITH h AS (
  SELECT o.*,
         ROW_NUMBER() OVER w AS n,
         LAG(preco_venda_cent)   OVER w AS pv0,
         LAG(preco_aluguel_cent) OVER w AS pa0,
         LAG(condominio_cent)    OVER w AS co0,
         LAG(iptu_cent)          OVER w AS ip0
  FROM oferta o WHERE o.anuncio_id = :anuncio
  WINDOW w AS (ORDER BY o.vigente_desde, o.id)
)
SELECT vigente_desde, visto_ate, preco_venda_cent, preco_aluguel_cent, condominio_cent, iptu_cent, total_mensal_cent,
       preco_anterior_fonte_cent,
       CASE WHEN n = 1 THEN 'inicial'
            WHEN preco_venda_cent IS NOT pv0 OR preco_aluguel_cent IS NOT pa0 THEN 'preco'
            WHEN condominio_cent IS NOT co0 OR iptu_cent IS NOT ip0 THEN 'custos'
            ELSE 'outro' END AS mudanca
FROM h ORDER BY vigente_desde, id
```

Saída para o anúncio X (aluguel R$ 8.496 → R$ 8.296 na V2): `['inicial', 'preco']`, aluguel em centavos `[849600, 829600]`, total `[899900, 879900]`. Para Y (só condomínio +R$ 100): `['inicial', 'custos']`. Para W (−R$ 0,50): `['inicial', 'preco']`: o histórico mostra a variação, o evento a ignora por tolerância. O intervalo entre estados é explícito: `visto_ate` do estado antigo (T1) e `vigente_desde` do novo (T2); entre os dois não houve observação [V].

### 2.6 "Visto pela última vez" e anúncio que sumiu

- Visto por último: `presenca.ultima_vez` (por monitoramento) e `anuncio.ultimo_visto` (global).
- Sumiu: o anúncio não apareceu nas últimas **N** verificações `ok` do monitoramento (N = `opcoes_json.sumico_apos`, padrão 3 [CONFIRMAR]). Verificações `parcial` e `falha` **não contam**: provado, uma falha HTTP 403 e uma execução parcial no meio não aceleram o sumiço.

```sql
SELECT p.anuncio_id, p.ultima_vez
FROM presenca p
LEFT JOIN marca_anuncio m ON m.monitoramento_id = p.monitoramento_id AND m.anuncio_id = p.anuncio_id
WHERE p.monitoramento_id = :mon
  AND COALESCE(m.excluido, 0) = 0
  AND (SELECT COUNT(*) FROM verificacao v
        WHERE v.monitoramento_id = p.monitoramento_id AND v.status = 'ok' AND v.id > p.ultima_verificacao_id) >= :n
ORDER BY p.ultima_vez DESC
```

Por que N = 3 e não 1: a paginação desloca itens entre páginas (a evidência dos 2 ids repetidos acima) e uma verificação com `max_pages` baixo pode não alcançar um anúncio ainda ativo. Resultado provado: depois de V3, Z (ausente em V2 e V3) é sumido com N=2 mas não com N=3; depois de V4, só Z é sumido com N=3, e F e G, que voltaram, não são. Anúncio excluído não aparece como sumido.

Limite do critério: o D20 filtra cidade/bairro depois da extração. Um anúncio que muda de cidade ou bairro e sai do filtro também "some" daquele monitoramento. Isso é o comportamento desejado, mas o texto da interface não deve dizer "anúncio removido" [NV: não há como distinguir os dois casos a partir da lista].

### 2.7 Lista e novidades

```sql
SELECT a.id, a.fonte, a.fonte_id, a.link, a.titulo, o.finalidade, o.preco_venda_cent, o.preco_aluguel_cent,
       o.condominio_cent, o.iptu_cent, o.total_mensal_cent, o.cidade, o.bairro,
       p.primeira_vez, p.ultima_vez,
       COALESCE(m.favorito, 0) AS favorito
FROM presenca p
JOIN anuncio a ON a.id = p.anuncio_id
JOIN oferta  o ON o.anuncio_id = a.id AND o.substituida_em IS NULL
LEFT JOIN marca_anuncio m ON m.monitoramento_id = p.monitoramento_id AND m.anuncio_id = p.anuncio_id
WHERE p.monitoramento_id = :mon
  AND COALESCE(m.excluido, 0) = 0
  AND (:finalidade IS NULL OR o.finalidade IN (:finalidade, 'ambas'))
  AND (:total_max IS NULL OR o.total_mensal_cent <= :total_max)
ORDER BY p.ultima_vez DESC, a.id
LIMIT :limite
```

```sql
SELECT e.id, e.tipo, e.dados_json, e.criado_em, a.fonte_id, a.titulo
FROM evento e JOIN anuncio a ON a.id = e.anuncio_id
WHERE e.monitoramento_id = :mon AND e.vista_em IS NULL
ORDER BY e.criado_em DESC, e.id DESC
```

Provado: a lista oculta excluídos, mostra o reaparecido, expõe favorito escopado (favorito em M1 não vale em M2) e o filtro `total_mensal <= R$ 5.000` devolveu 27 dos 58 anúncios. Apagar um monitoramento remove em cascata presença, verificações, eventos e marcas; `anuncio` e `oferta` ficam (são globais) e saem pela retenção.

### 2.8 Filtro de cidade e bairro (D20) e persistência

Recomendação [CONFIRMAR]: aplicar o filtro **antes de persistir**; o que o filtro descarta é contado em `verificacao.itens_filtrados` e nunca vira `anuncio`, `oferta` nem `presenca`. A alternativa (gravar tudo e filtrar na leitura) enche o banco com o estado inteiro de SP (a OLX devolve o estado todo, PoC-3) para dois ou três bairros de interesse e faz toda anúncio de outro município virar "novidade" na hora em que o filtro mudar. Item sem cidade (`NULL`) com filtro de cidade ativo: descartar e contar, nunca gravar.

## 3. Finalidade mista (venda e aluguel no mesmo item)

### 3.1 O que a OLX entrega de fato [V]

No único caso conhecido (listId 1558336549, página A da PoC-1) o payload tem **um** preço estruturado: `priceValue = "R$ 8.496"` e `real_estate_type = "Aluguel - casa em rua pública"`. A venda de R$ 2.000.000 e o aluguel de R$ 9.000,01 aparecem **somente no título**. O `oldPrice` é nulo, `installments` é `false`, `zapDetails` e `matchingAds` são nulos, e `properties` não traz preço de venda. Conclusão: sob a D18, **a OLX não permite detectar finalidade mista**. O modelo de dois campos suporta o caso, mas a fonte não o alimenta.

Frequência, medida nos 310 ids únicos das saídas `poc2/out/*.jsonl` (mesmo padrão de título "venda por ... ou aluguel por ..."): **19 anúncios (6,1%)**; no payload, 14 vieram como `aluguel` e 5 como `venda`, cada um com um único preço. Nenhum id aparece nas duas finalidades (as páginas não se sobrepõem) [V]. Não sei se a OLX publica o mesmo anúncio nas duas categorias com preços diferentes ou se o anúncio é de uma categoria só [NV]; só uma busca nova por venda e por aluguel no mesmo bairro responderia, e isso exigiria requisição.

### 3.2 Opções

| Opção | Como fica | Prós | Contras |
| --- | --- | --- | --- |
| **A. `finalidade` com 3 valores e dois preços** (recomendada) | Uma linha de `anuncio`, uma `oferta` com `preco_venda_cent` e `preco_aluguel_cent` ambos preenchidos e `finalidade = 'ambas'` | Cabe na D19 sem tabela nova; um anúncio, uma notificação; aparece em busca de compra e de aluguel; o banco impõe a coerência por `CHECK` | A OLX não preenche os dois: na prática o item entra como `aluguel` ou `venda` conforme `real_estate_type` |
| B. Dois anúncios virtuais (`listId#venda`, `listId#aluguel`) | Duas linhas de `anuncio` com `fonte_id` sintético | Cada finalidade tem histórico próprio | Quebra a identidade pelo `listId`; notificação dupla; a segunda perna só existiria se lida do título |
| C. Ler o segundo preço do título | Extração por regex do título | Capturaria o caso | **Proibido pela D18** (4 de 18 títulos divergiam do total na PoC-2) |
| D. Campo `finalidade` único, ignorar o outro preço | Como a spec da PoC-2 faz hoje | Simples | Perde a informação quando a fonte a fornecer; força `CHECK` menos expressivo |

### 3.3 Recomendação [CONFIRMAR]

Opção A. Regras que ficaram no código e no `CHECK`:

- `finalidade` é **derivada dos preços estruturados**: os dois preços presentes → `ambas`; só venda → `venda`; só aluguel → `aluguel`; nenhum → vale o prefixo de `real_estate_type` (ex.: "sob consulta"). O primeiro teste que fiz usou a finalidade do prefixo e o `CHECK` rejeitou um item cujo preço de aluguel sumiu e sobrou só o de venda: a derivação pelos preços corrigiu isso [V].
- Filtro de monitoramento: "compra" = `finalidade IN ('venda','ambas')`; "aluguel" = `IN ('aluguel','ambas')`; o mesmo anúncio aparece nos dois.
- `total_mensal` é gerado só do aluguel, mesmo em `ambas` (provado: R$ 4.886 + 1.392 + 222 = R$ 6.500).
- Queda de preço é detectada por campo: queda de venda de R$ 2.000.000 para R$ 1.900.000 num item `ambas` foi detectada como `preco_venda` [V].
- Decisão para o usuário: aceitar que, **enquanto a OLX só entregar um preço estruturado, itens de título misto aparecem apenas na finalidade do prefixo** (o exemplo real entra como aluguel de R$ 8.496 e não aparece na busca de compra; os 5 itens de título misto que a OLX listou como venda não aparecem na busca de aluguel). Com 6,1% dos anúncios nesse caso, a perda é pequena, mas não é zero, ou autorizar um estudo futuro da página de detalhe do anúncio para ver se ela expõe os dois preços [NV: não verificado, exigiria requisição nova].

## 4. Identidade e deduplicação

- **Identidade**: `(fonte, fonte_id)`, com `fonte_id` em `TEXT` (o `listId` da OLX; nada assume que seja numérico). Mesmo `fonte_id` em fontes diferentes não colide (testado).
- **O link não é identidade.** No payload real o link termina com o `listId` nos 100 itens de A e D, e o slug do link vem do título (`...-venda-por-r-2-000-000-00-ou-aluguel-...-1558336549`) [V]. Que o slug mude quando o anunciante edita o título é **[NV]** (não há duas capturas do mesmo anúncio com título diferente). O modelo tolera os dois casos: link e título são atualizados no lugar (`ON CONFLICT DO UPDATE`), sem criar anúncio nem estado de oferta (testado). O Busca-rodas usa o link normalizado como identidade (`anuncio.link UNIQUE`), então uma mudança de slug cria um anúncio novo e uma novidade falsa; essa fragilidade é o que a identidade por `listId` remove.
- **Republicação**: se o anunciante republica e a OLX gera um `listId` novo, é outro anúncio (novidade legítima na visão da fonte). Esse é o caso que a deduplicação futura endereça; não há como tratá-lo só com a identidade [NV: não sei com que frequência a OLX renova o `listId`].
- **Espaço para dedupe entre fontes, sem implementar**: `anuncio.chave_similaridade TEXT NULL`, reservada e sempre `NULL` no MVP (testado). Proposta de conteúdo, para o dia em que houver segunda fonte: hash de `(finalidade, tipo_imovel normalizado, uf, cidade, bairro normalizado, faixa de área, quartos, banheiros, vagas)`; o preço entra só como critério de desempate, nunca na chave. Quando a funcionalidade for implementada, o passo seguinte é a migração `0002` com o índice sobre essa coluna e uma tabela `anuncio_grupo` (grupo de anúncios que representam o mesmo imóvel) com notificação por grupo. Não criei o índice agora para não pagar escrita por uma coluna vazia.

## 5. Comparação com o Busca-rodas

Base lida: `Scraper/db.py` (schema v4, no worktree), `offer_store.py` do `origin/main` (1177 linhas, inclui a PR #12) e a PR #10 (`feat/dedup-oferta`, schema v5, `docs/DESENHO_DEDUP_OFERTA.md`) [V].

| Tema | Busca-rodas v4 / PR #10 | Novo projeto | Por quê |
| --- | --- | --- | --- |
| Identidade do anúncio | `anuncio.link UNIQUE` (link normalizado: tira só `utm_*`/`fbclid`) | `UNIQUE(fonte, fonte_id)`; link atualizado no lugar | Slug do título torna o link instável; decisão de identidade pelo `listId` |
| Oferta | Uma linha por anúncio por verificação (v4); v5 só a linha de entrada + `oferta_estado` | `oferta` = estado versionado (equivale ao `oferta_estado` da v5); a entrada vira `presenca` + `evento` | Mede-se no Busca-rodas 96,8% de linhas redundantes; aqui nasce deduplicado |
| Presença por monitoramento | v4: derivada de `oferta ⨝ verificacao`; v5: `anuncio_monitoramento` | `presenca` (mesma ideia da v5) + `ultima_oferta_id` em vez de `ultimo_preco` | Sem duplicar preço; e serve para mais de um campo de preço |
| Novidade | `oferta.descobridora` + `verificacao.vista` | `evento` (tipo, `vista_em`, `notificado_em`) | Um registro explícito por evento |
| Primeira execução | Global: `COUNT(*) FROM verificacao = 0` | **Por monitoramento** (`verificacao.baseline`) | Um monitoramento criado depois dos outros não inunda de novidades; no Busca-rodas, um monitoramento criado depois vê toda a sua lista inicial como novidade (a regra Q8a, "mesmo link é novidade em M1 e M2", faz isso de propósito; para imóveis, 50 anúncios iniciais não são novidade) [CONFIRMAR] |
| Favorito e exclusão | Colunas globais em `anuncio` **e** `marca_anuncio` escopada; consultas com `COALESCE(ma.x, a.x)` | Só `marca_anuncio` | Remove o legado global (você pediu para eliminar as flags globais legadas) |
| Reaparecimento | Desfaz sempre que o link volta (B-014/B-021) | Só se houve ausência (`encerrado`); `descartado` nunca desfaz | Seção 2.3 |
| Parâmetros | Tabela `monitoramento_parametro` com `marca, modelo, ano_min, ano_max, preco_min, preco_max, localizacao` | `monitoramento.parametros_json` validado pelo Pydantic da vertical (+ `parametros_versao`) | Remove marca/modelo/ano do núcleo; parâmetros de imóveis são outros (tipo, bairro, quartos, área) e a 2ª vertical terá outros |
| `data_leilao` | Coluna fixa em `oferta` e `oferta_estado` | Removida | É de veículos/leilão; extras sem coluna vão em `atributos_json` |
| `detalhes` | JSON livre em `oferta` | Colunas tipadas (`area_m2`, `quartos`...) + `atributos_json` | Filtro e índice por coluna; o mapa nome-da-fonte → campo já é dado (spec) |
| Preço | `REAL` único | Centavos `INTEGER`, venda e aluguel separados, condomínio e IPTU, total gerado | D19 |
| Localização | Colunas `localizacao`, `uf`, `cidade`, `bairro` e normalizador de data colada na OLX | `uf`, `cidade`, `bairro` estruturados + `localizacao_texto` | O payload RSC já é estruturado: o problema da "data colada no texto do card" (HTML) deixa de existir [V: PR #10 §5.2; fixtures atuais trazem `locationDetails`] |
| UF herdada | `estado_oferta.py` herda UF ausente se a localização é igual | Não portar | Resolve falha de scraping de HTML; no payload estruturado a UF vem sempre |
| Versão do schema | `schema_info` de uma linha, migrações em código, arquivar e recriar abaixo da v4, ALTER aditivo sem versão | SQL numerado + `schema_version` com checksum | D15; elimina o estado em que o banco "é v4 mas tem colunas da v5" |
| Assinaturas push | `subscriptions.json` em disco, lista global | `push_assinatura` no banco | Atômico com o resto; desativa por 404/410 |
| Frequência | Presets `30m...diario` com CHECK implícito | `frequencia TEXT` validada na aplicação | Não amarra o banco a presets |
| Concorrência | `threading.Lock` global + conexão por operação + `BEGIN IMMEDIATE` (PR #10) | Igual, mais `query_only` nos leitores | Seção 6.2 |
| Retenção | Nenhuma; `deletar_monitoramento` apaga ofertas à mão | Cascata declarada no DDL + política de retenção (seção 6.4) | |

O que **portar** quase sem mudança: a ideia de presença por monitoramento e estado global com índice único parcial (PR #10); `BEGIN IMMEDIATE` antes de qualquer leitura; deduplicar ofertas por identidade dentro da verificação (a PR #10 corrigiu um caso em que o mesmo anúncio duas vezes virava novidade e queda); reaparecimento com precedência sobre queda; backup `VACUUM INTO` antes de migrar. O que **não** portar: o arquivamento de bancos antigos (Q10), `_migrar_vN` ad hoc, normalização de data da OLX, herança de UF.

Nota de revisão da PR #10: a interação "excluir um anúncio ainda listado" descrita na seção 2.3 existe no desenho dela (B-014/B-021) e vale a pena reportar lá se ainda couber [NV: não executei a PR #10, só li o desenho e o código].

## 6. Migrações, concorrência, tamanho e retenção

### 6.1 Migrações

- Arquivos `migrations/NNNN_nome.sql` (4 dígitos, sem buracos), aplicados em ordem; tabela `schema_version(versao, nome, checksum, aplicado_em)`.
- Cada migração roda numa transação (`BEGIN IMMEDIATE; ...; INSERT INTO schema_version ...; COMMIT;` num único `executescript`). Em falha, `ROLLBACK`: a tabela `lixo` criada antes do erro **não existe** depois (DDL é transacional no SQLite) [V].
- Checksum SHA-256: migração já aplicada e editada é recusada; buraco de numeração e banco mais novo que o código também [V].
- Backup automático `VACUUM INTO '<db>.pre-NNNN.bak'` antes de aplicar uma migração a um banco que já tem dados [V]. Se o backup daquela versão já existe, é reaproveitado (uma migração que falha a cada boot não acumula cópias; mesma ideia da PR #10). Que `VACUUM INTO` recusa um arquivo de destino existente é comportamento documentado do SQLite que **não testei** [NV].
- Só para frente: sem migração de descida; o rollback é o backup.
- Alterações que o SQLite não faz por `ALTER` (mudar tipo, remover `CHECK`) usam o padrão de recriar a tabela (`CREATE _nova`, `INSERT SELECT`, `DROP`, `RENAME`), com `PRAGMA foreign_keys=OFF` **fora** da transação. Colunas geradas `STORED` só podem ser incluídas na criação da tabela, não por `ALTER ADD COLUMN`; mudar `total_mensal_cent` é, portanto, uma recriação [NV: não testei o procedimento].
- Os mesmos arquivos são carregados pelo teste (`migrar` num `:memory:`), então a suíte exercita o DDL real.
- Estrutura sugerida por componente: `platform/migrations/` contém este modelo. Enquanto houver uma única vertical, `oferta` (colunas de imóvel) fica aqui [CONFIRMAR]; a 2ª vertical traria sua própria tabela de oferta por migração própria (a plataforma só depende de `anuncio`, `presenca`, `marca_anuncio`, `evento`, e o ponteiro `presenca.ultima_oferta_id` seria específico por vertical).

### 6.2 WAL e concorrência (API e scheduler no mesmo processo)

Recomendação:

- `PRAGMA journal_mode=WAL`, `synchronous=NORMAL`, `foreign_keys=ON`, `busy_timeout=5000` em toda conexão (feito em `repo.abrir`).
- **Rede fora da transação**: o scraping (segundos) acontece antes; a persistência de uma verificação (250 anúncios) é uma transação de ~45 ms [V simulação], então a janela de escritor único é curta.
- Escritor: um `threading.Lock` por processo e `BEGIN IMMEDIATE` antes de qualquer leitura (evita o `SQLITE_BUSY` tardio de uma transação que leu e depois tenta escrever, e dispensa depender do início implícito do módulo `sqlite3`, que muda entre versões do Python; a PR #10 chegou à mesma conclusão).
- Leitores da API: conexão curta por requisição com `PRAGMA query_only=ON`. FastAPI síncrono (`def`) roda em thread pool; funções `async def` devem chamar o SQLite por `asyncio.to_thread` para não travar o loop.
- Provado [V]: um leitor lê o snapshot anterior durante uma escrita aberta sem esperar (0,1 ms) e vê o dado novo depois do commit; conexão `query_only` recusa escrita; um segundo escritor sem timeout recebe `database is locked`; com `busy_timeout=5000` espera 0,66 s e entra.
- Atenção a Docker (D15 prevê `docker-compose`): o WAL usa memória compartilhada e **não funciona de forma confiável em compartilhamento de rede nem em bind mounts de outro sistema de arquivos** (por exemplo pasta do Windows montada num contêiner Linux) [NV: não testado neste ambiente]. Colocar o arquivo `.db` num volume nomeado, ou rodar o servidor nativo no Windows.
- Se o processo for dividido em dois (CLI avulso e serviço), o mesmo desenho vale entre processos; `BEGIN IMMEDIATE` mais `busy_timeout` os serializam.
- Manutenção: `PRAGMA optimize` ao encerrar e `wal_checkpoint(TRUNCATE)` periódico (por exemplo diário); `VACUUM` só manual.

### 6.3 Tamanho esperado

Simulação [V] (`verificar.py --sim 30`): 1 monitoramento, janela de 250 anúncios, uma verificação por hora, 30 dias, renovação de ~4,7% por dia e ~1,2% de mudança de preço por dia (parâmetros inventados por mim, **[NV]** contra a OLX real).

| Medida | Valor |
| --- | --- |
| Verificações / anúncios / ofertas / presenças / eventos | 720 / 641 / 723 / 641 / 473 |
| Arquivo após checkpoint | 808 KiB |
| Tempo de escrita por verificação (250 anúncios) | ~43 ms |
| `oferta` (tabela + índices) | ~436 bytes por linha |
| Sem deduplicação | 180.000 linhas de oferta = ~75 MiB em 30 dias (~900 MiB/ano por monitoramento) |
| Extrapolação linear | ~10 MiB por ano por monitoramento desse porte |

Referência do Busca-rodas medida na PR #10: 311 verificações, 594 anúncios, 45.730 ofertas, 13,1 MB em 30 dias, 97% do arquivo em `oferta` e seus índices [V, lido do desenho].

Para uma busca de 5 páginas (250 anúncios) por hora e 5 monitoramentos, a ordem de grandeza é dezenas de MiB por ano. O banco deixa de ser preocupação de espaço; o custo é de escrita (cada verificação faz ~3 `UPDATE` por anúncio: `anuncio.ultimo_visto`, `oferta.visto_ate`, `presenca`).

### 6.4 Política de retenção (recomendada, [CONFIRMAR])

| Dado | Política | Motivo |
| --- | --- | --- |
| `oferta` | Sem poda; cai por cascata quando o anúncio é removido | Cresce com mudanças reais, não com verificações |
| `verificacao` | **Não podar no MVP** (~85 bytes por linha na simulação, até ~150 com índice e estatísticas; ~1,3 MB/ano por monitoramento horário) | A consulta de sumiço depende da sequência de ids das verificações `ok`; podar quebraria a contagem. Reavaliar ao passar de 100 mil linhas |
| `anuncio` e dependentes | Apagar quem não é visto há mais de 365 dias e não é favorito em nenhum monitoramento (`SQL_RETENCAO_ANUNCIOS`) | Cascata leva `oferta`, `presenca`, `marca_anuncio`, `evento` |
| `evento` | Apagar vistos há mais de 90 dias (`SQL_RETENCAO_EVENTOS`) | O que importa é o que está pendente ou recente |
| Monitoramento arquivado | Nada | Arquivar preserva o histórico (glossário do Busca-rodas) |

Provado [V]: com 7 anúncios, a retenção apagou os 3 sumidos há mais de um ano, manteve o favorito antigo, não deixou órfãos em `oferta`/`presenca` e apagou os eventos vistos antigos.

```sql
DELETE FROM anuncio
WHERE ultimo_visto < :corte
  AND NOT EXISTS (SELECT 1 FROM marca_anuncio m WHERE m.anuncio_id = anuncio.id AND m.favorito = 1);

DELETE FROM evento WHERE vista_em IS NOT NULL AND vista_em < :corte;
```

## 7. Decisões recomendadas que precisam do aval do usuário

| # | Decisão recomendada | Alternativa |
| --- | --- | --- |
| C1 | Dinheiro em centavos `INTEGER` (colunas `*_cent`) | `REAL` como no Busca-rodas |
| C2 | Finalidade `venda`/`aluguel`/`ambas`, derivada dos preços estruturados; aceitar que a OLX não fornece o 2º preço (item misto entra pelo prefixo) | Estudar a página de detalhe (requisição nova) |
| C3 | Baseline **por monitoramento** (execuções até a primeira `ok` não geram novidade) | Baseline global, como o Busca-rodas |
| C4 | Alerta de queda: só `preco_venda` e `preco_aluguel`, tolerância R$ 1,00, só queda, condomínio/IPTU fora | Alertar também mudança do total; tolerância percentual |
| C5 | Exclusão com `motivo` (`encerrado` reaparece só após ausência; `descartado` nunca) | Sempre desfazer ao voltar (Busca-rodas) |
| C6 | Sumiço = ausente em N = 3 verificações `ok` | N = 1 ou 2 |
| C7 | `oferta` só por mudança de estado (nasce deduplicada) | Uma linha por verificação (simples, mas ~900 MiB/ano por monitoramento) |
| C8 | `oferta` com colunas tipadas de imóvel na plataforma; 2ª vertical cria sua tabela | `oferta` genérica com `dados_json` e colunas geradas |
| C9 | Datas em UTC com `Z` (o Busca-rodas usa horário local sem fuso) | Local |
| C10 | Filtro de cidade/bairro (D20) antes de persistir; contado em `itens_filtrados` | Gravar tudo e filtrar na leitura |
| C11 | Retenção: anúncios sumidos há 365 dias sem favorito, eventos vistos há 90 dias, `verificacao` sem poda | Outros prazos |
| C12 | SQLite mínimo 3.37 (`STRICT`) | Remover `STRICT` e aceitar 3.31 |
| C13 | Um objeto JSON de parâmetros por monitoramento (listas de cidades/bairros dentro dele) | Tabela filha `monitoramento_busca` |
| C14 | Spec da OLX passa a extrair `oldPrice`, `isFeatured`, `hasRealEstateHighlight`, `fixedOnTop` | Ignorar flags e `oldPrice` |

Pendências desta modelagem que o estudo **não** resolve: terrenos e comercial (o campo `tipo_imovel` guarda o texto da fonte; uma coluna `tipo` normalizada fica para depois do S1) e o espaçamento dinâmico de requisições (S2, que provavelmente pedirá uma tabela de estado por fonte para o disjuntor; não incluída).

## 8. Resultados do script de verificação

Comando: `python -X utf8 verificar.py --sim 30` (`python`). Resultado: **98 de 98 verificações passaram**, código de saída 0. Durante o desenvolvimento o script já pegou um defeito de modelagem real (finalidade vinda do prefixo, incoerente com os preços, rejeitada pelo `CHECK`), corrigido derivando a finalidade dos preços (seção 3.3). Saída completa:

```text
python 3.11.15, sqlite 3.53.1; itens: A=50 D=50 venda_casas=50

=== 1. DDL: aplica 0001 e inspeciona ===
  tabelas: anuncio, evento, marca_anuncio, monitoramento, oferta, presenca, push_assinatura, schema_version, verificacao
  indices: idx_anuncio_ultimo_visto, idx_evento_anuncio, idx_evento_nao_vistos, idx_evento_pendentes, idx_marca_anuncio, idx_marca_favoritos, idx_oferta_corrente_local, idx_oferta_corrente_total, idx_oferta_historico, idx_presenca_anuncio, idx_presenca_ultima, idx_verificacao_mon, ux_oferta_corrente
  [OK]   9 tabelas criadas (9)
  [OK]   foreign_key_check vazio
  [OK]   integrity_check ok
  [OK]   journal_mode=WAL (em arquivo; memoria em :memory:)

=== 1b. CHECKs e restricoes (D19/D18) ===
  [OK]   preco_venda sem finalidade e rejeitado
  [OK]   preco_aluguel com finalidade='venda' e rejeitado
  [OK]   finalidade='ambas' sem os dois precos e rejeitada
  [OK]   preco negativo e rejeitado
  [OK]   finalidade invalida e rejeitada
  [OK]   oferta sem finalidade e sem preco e aceita (ex.: 'aluguel de quartos' da PoC-2)
  [OK]   condominio 0 e diferente de ausente (NULL)
  [OK]   total_mensal = aluguel + condominio(0) + iptu ausente(0); total_completo=0 (iptu ausente)
  [OK]   indice unico parcial: no maximo uma oferta corrente por anuncio
  [OK]   venda: total_mensal e total_completo sao NULL (D19)
  [OK]   UNIQUE(fonte, fonte_id) impede anuncio duplicado
  [OK]   parametros_json precisa ser um objeto JSON valido

=== 2. Cenario principal: dados reais (A = 50 anuncios de aluguel, D = pagina 2) ===
  D tem 2 ids em comum com A; usando 10 novos de D
  [OK]   V1 de M1 e baseline: 0 novidades
  [OK]   50 presencas
  [OK]   nenhum evento na baseline
  [OK]   coluna gerada total_mensal_cent == total_mensal da PoC-2 nos 50 itens (divergentes=0)
  [OK]   anuncio 'venda ou aluguel' do titulo: payload so tem o aluguel -> ('aluguel', None, 849600, 0); condominio 0 preservado
  [OK]   1 item sem finalidade reconhecida entrou com preco nulo (None)
  [OK]   V2: 10 novidades (exatamente os 10 ids novos de D)
  [OK]   V2: 1 queda (X caiu R$ 200); Y (so condominio) e W (R$ 0,50) nao geram evento
  [OK]   novidades = anuncios de D que nao estavam em A
  [OK]   evento de queda com de/para em centavos: {"campo": "preco_aluguel", "de_cent": 849600, "para_cent": 829600}
  [OK]   oferta: 50 + 3 estados novos (X,Y,W) + 10 novos = 63 (nao ha linha por verificacao)
  [OK]   flag de destaque atualizada sem criar estado novo (destaque nao e mudanca de preco nem novidade)
  [OK]   mudanca de link: mesmo anuncio (fonte, listId), link atualizado no lugar
  [OK]   historico X (queda): ['inicial', 'preco']; aluguel(cent)=[849600, 829600] total=[899900, 879900]
  [OK]   historico Y (condominio): ['inicial', 'custos']; aluguel(cent)=[800000, 800000] total=[884000, 894000]
  [OK]   historico W (R$ 0,50): ['inicial', 'preco']; aluguel(cent)=[230000, 229950] total=[262000, 261950]
  [OK]   periodo: ate T1 valia o preco A; a partir de T2 o preco B (intervalo nao observado explicito)
  [OK]   M2 tem baseline propria (nao herda a do M1): novo monitoramento nao inunda de novidades
  [OK]   V3: sem novidades; E (excluido e ainda listado) NAO reaparece
  [OK]   E segue excluido: nao houve verificacao 'ok' sem ele entre as vistas
  [OK]   apos V3: Z ausente em 2 verificacoes ok -> 'sumiu' com N=2, ainda nao com N=3 (falha e parcial nao contam)
  [OK]   M2 V2: ANC e novidade em M2 (primeira vez NESTE monitoramento) mesmo ja existindo no sistema
  [OK]   ANC nao e novidade em M1 (ja estava la desde a baseline): novidade e POR monitoramento
  [OK]   1 anuncio, 2 presencas (M1 e M2)
  [OK]   V4: F (encerrado, ausente em V3, voltou) reaparece
  [OK]   exclusao de F foi desfeita
  [OK]   G ('descartado') nao reaparece mesmo ausente e de volta
  [OK]   E continua excluido (nunca saiu da lista)
  [OK]   queda de ANC chega a M1 mesmo tendo sido gravada antes por M2 (base da comparacao = ultima oferta vista por M1)
  [OK]   apos V4: unico 'sumido' (N=3) e Z; F e G voltaram
  [OK]   'visto pela ultima vez' de Z em M1 = 2026-12-04T01:00:00Z (primeira_vez 2026-12-04T01:00:00Z)
  [OK]   lista de M1 (58): oculta excluidos, mostra o reaparecido
  [OK]   favorito escopado por monitoramento
  [OK]   favorito de M1 nao vale em M2
  [OK]   filtro total mensal <= R$ 5.000: 27 de 58
  [OK]   exclusao nao apaga oferta/historico
  [OK]   verificacao sem mudanca: 0 linhas novas em oferta, 0 eventos
  [OK]   anuncio duplicado na mesma verificacao conta uma vez
  [OK]   marcar como vistas (13 eventos) nao altera historico
  [OK]   apagar monitoramento: presenca/verificacao/eventos/marcas caem em cascata; anuncio e oferta ficam

=== 3. Finalidade mista (venda E aluguel no mesmo item) ===
  [OK]   item sintetico com dois precos -> ('ambas', 200000000, 488600, 650000)
  [OK]   aparece nas buscas de aluguel e de compra (uma linha de anuncio, dois filtros)
  [OK]   continua sendo UM anuncio (nao se desdobra em dois)
  [OK]   queda do preco de venda e detectada no campo certo
  [OK]   se o aluguel some do payload, o item volta a 'venda' sem evento de queda

=== 4. Identidade: listId por fonte, link muda, outra fonte, chave de similaridade reservada ===
  [OK]   mesmo fonte_id em fontes diferentes = anuncios diferentes; mesmo (fonte, listId) com link/titulo novos = o mesmo
  [OK]   link atualizado no lugar
  [OK]   mudar link/titulo nao cria estado de oferta (nao e dado, D18)
  [OK]   chave_similaridade reservada, sempre NULL no MVP
  [OK]   nos 100 itens de A e D o listId e o sufixo do link

=== 5. Baseline com execucao parcial e primeira execucao falha ===
  [OK]   1a execucao parcial e baseline
  [OK]   2a execucao (1a 'ok') ainda e baseline: 30 anuncios da pagina 3 nao viram 'novos'
  [OK]   3a execucao ja gera novidades

=== 6. EXPLAIN QUERY PLAN (indices justificados pelas consultas) ===
  - upsert/identidade (anuncio por fonte+listId):
      SEARCH anuncio USING COVERING INDEX sqlite_autoindex_anuncio_1 (fonte=? AND fonte_id=?)
  [OK]   sem varredura completa: upsert/identidade (anuncio por fonte+listId)
  - oferta corrente do anuncio:
      SEARCH oferta USING INDEX ux_oferta_corrente (anuncio_id=?)
  [OK]   sem varredura completa: oferta corrente do anuncio
  - presenca (novidade):
      SEARCH presenca USING PRIMARY KEY (monitoramento_id=? AND anuncio_id=?)
  [OK]   sem varredura completa: presenca (novidade)
  - lista do monitoramento:
      SEARCH p USING PRIMARY KEY (monitoramento_id=?)
      SEARCH o USING INDEX ux_oferta_corrente (anuncio_id=?)
      SEARCH a USING INTEGER PRIMARY KEY (rowid=?)
      SEARCH m USING PRIMARY KEY (monitoramento_id=? AND anuncio_id=?) LEFT-JOIN
      USE TEMP B-TREE FOR ORDER BY
  [OK]   sem varredura completa: lista do monitoramento
  - sumidos:
      SEARCH p USING PRIMARY KEY (monitoramento_id=?)
      CORRELATED SCALAR SUBQUERY 1
      SEARCH v USING INDEX idx_verificacao_mon (monitoramento_id=? AND id>?)
      SEARCH m USING PRIMARY KEY (monitoramento_id=? AND anuncio_id=?) LEFT-JOIN
      USE TEMP B-TREE FOR ORDER BY
  [OK]   sem varredura completa: sumidos
  - novidades nao vistas:
      SEARCH e USING INDEX idx_evento_nao_vistos (monitoramento_id=?)
      SEARCH a USING INTEGER PRIMARY KEY (rowid=?)
      USE TEMP B-TREE FOR LAST TERM OF ORDER BY
  [OK]   sem varredura completa: novidades nao vistas
  - historico de preco:
      CO-ROUTINE h
      CO-ROUTINE (subquery-3)
      SEARCH o USING INDEX idx_oferta_historico (anuncio_id=?)
      SCAN (subquery-3)
      SCAN h
      USE TEMP B-TREE FOR ORDER BY
  [OK]   sem varredura completa: historico de preco
  - gap de reaparecimento:
      SEARCH verificacao USING INDEX idx_verificacao_mon (monitoramento_id=? AND id>? AND id<?)
  [OK]   sem varredura completa: gap de reaparecimento
  - eventos pendentes de push:
      SCAN evento USING INDEX idx_evento_pendentes
  [OK]   sem varredura completa: eventos pendentes de push
  - retencao: anuncios nao vistos:
      SEARCH anuncio USING COVERING INDEX idx_anuncio_ultimo_visto (ultimo_visto<?)
  [OK]   sem varredura completa: retencao: anuncios nao vistos
  - favoritos do monitoramento:
      SEARCH marca_anuncio USING COVERING INDEX idx_marca_favoritos (monitoramento_id=?)
  [OK]   sem varredura completa: favoritos do monitoramento

=== 6b. Politica de retencao ===
  [OK]   retencao apaga 3 anuncios sumidos ha > 1 ano e mantem o favorito: 4 de 7
  [OK]   cascata sem orfaos em oferta/presenca
  [OK]   eventos vistos antigos apagados

=== 7. Runner de migracoes (SQL numerado + schema_version) ===
  [OK]   aplica 0001 em banco vazio
  [OK]   reexecutar e idempotente
  [OK]   0002 aplicada; backup VACUUM INTO criado antes (banco ja tinha dados)
  [OK]   0003 quebrada falhou: falha na migracao 0003: no such table: tabela_que_nao_existe
  [OK]   falha reverteu TUDO (a tabela 'lixo' criada antes do erro nao existe): DDL e atomico
  [OK]   schema_version continua em 2; conexao sem transacao aberta
  [OK]   migracao ja aplicada e editada: detectada por checksum
  [OK]   buraco na numeracao (0003 ausente) e rejeitado
  [OK]   banco mais novo que o codigo: recusa subir

=== 8. WAL e concorrencia (leitor nao bloqueia, escritor espera o escritor) ===
  [OK]   leitor le o snapshot anterior durante a escrita sem esperar (0.1 ms)
  [OK]   conexao de leitura (query_only) recusa escrita
  [OK]   segundo escritor sem busy_timeout: 'database is locked'
  [OK]   segundo escritor com busy_timeout=5000 espera (0.64 s) e entra apos o commit do primeiro
  [OK]   leitor ve o dado novo depois do commit

=== 9. Tamanho dos dados (simulacao) ===
  30 dias, 720 verificacoes x 250 anuncios, 1 monitoramento: 31.7 s (44 ms por verificacao)
  linhas: {'verificacao': 720, 'anuncio': 641, 'oferta': 723, 'presenca': 641, 'evento': 473}; arquivo: 808 KiB
  bytes por tabela/indice (dbstat): {'oferta': 233472, 'anuncio': 172032, 'verificacao': 61440, 'presenca': 45056, 'evento': 32768, 'idx_oferta_historico': 32768}
  oferta (tabela + indices): 436 bytes/linha; sem deduplicacao teria 180000 linhas = 74.9 MiB so em 30 dias
  [OK]   oferta cresce com mudancas (723 linhas), nao com verificacoes (180000 seriam gravadas sem dedup)
  extrapolacao linear (1 monitoramento, 250 anuncios na janela, a cada 1 h, ~4,7%/dia de renovacao): ~9.6 MiB/ano; 1149 bytes por verificacao em media (inclui o crescimento de anuncio/oferta por renovacao)

RESUMO: 98/98 verificacoes passaram
```

### 8.1 Limites do que foi provado

- Os dados são as saídas da PoC-2 e das fixtures locais de um dia (2026-12-03/04); as mudanças de preço, de link e de condomínio, as exclusões e as ausências foram **simuladas** por mim sobre elas (a OLX real não foi consultada).
- O tempo de 43 ms por verificação é de uma máquina de desenvolvimento com SSD, SQLite 3.53.1; não foi medido em outro hardware [NV].
- O teste de concorrência usa threads num processo; não testa dois processos nem Docker.
- A implementação em `repo.py` é de referência: não trata `PRAGMA user_version`, nem logs, nem valida o JSON de parâmetros (isso é da vertical).
