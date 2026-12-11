-- 0001_inicial.sql  (S3 revisado pela D37: tipagem mais forte; substitui a proposta 06 de saude da fonte)
-- Convencoes:
--   * datas: TEXT ISO-8601 em UTC com Z ('2026-12-04T10:00:00Z'); o banco confere o FORMATO (GLOB) e a VALIDADE (ida e volta por strftime: 31 de fevereiro e rejeitado)
--   * dinheiro: INTEGER em centavos (colunas *_cent)
--   * booleanos: INTEGER 0/1 com CHECK
--   * STRICT (SQLite >= 3.37) + chaves estrangeiras ligadas (PRAGMA foreign_keys=ON em toda conexao)
--   * conjuntos FECHADOS que o codigo controla: CHECK (... IN (...)), espelhado num StrEnum e conferido por teste
--   * conjuntos ABERTOS (vertical, fonte, dominio, tipo_imovel): tabela de lookup + chave estrangeira
--   * JSON: TEXT com CHECK (json_valid(...))
-- A tabela schema_version e criada pelo runner antes desta migracao.

CREATE TABLE IF NOT EXISTS schema_version (
    versao      INTEGER PRIMARY KEY,
    nome        TEXT NOT NULL,
    checksum    TEXT NOT NULL,
    aplicado_em TEXT NOT NULL CHECK (aplicado_em IS NULL OR (aplicado_em GLOB '????-??-??T??:??:??Z' AND strftime('%Y-%m-%dT%H:%M:%SZ', aplicado_em) = aplicado_em))
) STRICT;

-- ---------------------------------------------------------------------------------------------
-- Catalogo (espelho do que as specs declaram; a plataforma sincroniza na subida do servidor).
-- A fonte de verdade continua sendo o arquivo (YAML da fonte, schema da vertical): o banco guarda o
-- hash para detectar mudanca e as chaves para a integridade referencial.
-- ---------------------------------------------------------------------------------------------
CREATE TABLE vertical (
    id            INTEGER PRIMARY KEY,
    slug          TEXT NOT NULL UNIQUE CHECK (length(slug) > 0 AND slug NOT GLOB '*[^a-z0-9-]*'),   -- 'imoveis'
    nome          TEXT NOT NULL CHECK (length(trim(nome)) > 0),
    schema_versao INTEGER NOT NULL CHECK (schema_versao >= 1),   -- versao do schema de campos da vertical (Pydantic)
    schema_hash   TEXT NOT NULL CHECK (length(schema_hash) = 64 AND schema_hash NOT GLOB '*[^0-9a-f]*'),   -- sha256 (hex minusculo) do arquivo de schema
    criado_em     TEXT NOT NULL  CHECK (criado_em IS NULL OR (criado_em GLOB '????-??-??T??:??:??Z' AND strftime('%Y-%m-%dT%H:%M:%SZ', criado_em) = criado_em)),
    atualizado_em TEXT NOT NULL  CHECK (atualizado_em IS NULL OR (atualizado_em GLOB '????-??-??T??:??:??Z' AND strftime('%Y-%m-%dT%H:%M:%SZ', atualizado_em) = atualizado_em))
) STRICT;

CREATE TABLE dominio (               -- espacamento e disjuntor de requisicao sao POR DOMINIO (S2): varias fontes dividem um
    id            INTEGER PRIMARY KEY,
    host          TEXT NOT NULL UNIQUE CHECK (host = lower(host) AND host NOT GLOB '*[^a-z0-9.-]*' AND host NOT GLOB '*..*' AND host NOT GLOB '.*' AND host NOT GLOB '*.' AND length(host) > 0),   -- 'www.olx.com.br'
    multiplicador REAL NOT NULL DEFAULT 1.0 CHECK (multiplicador > 0),   -- x2 apos 429/403, x1,5 apos lentidao, x0,8 de decaimento
    proxima_em    TEXT  CHECK (proxima_em IS NULL OR (proxima_em GLOB '????-??-??T??:??:??Z' AND strftime('%Y-%m-%dT%H:%M:%SZ', proxima_em) = proxima_em)),                                       -- nao esquecer o Retry-After ao reiniciar
    sequencia_ok  INTEGER NOT NULL DEFAULT 0 CHECK (sequencia_ok >= 0),
    atualizado_em TEXT NOT NULL  CHECK (atualizado_em IS NULL OR (atualizado_em GLOB '????-??-??T??:??:??Z' AND strftime('%Y-%m-%dT%H:%M:%SZ', atualizado_em) = atualizado_em))
) STRICT;

CREATE TABLE fonte (
    id                 INTEGER PRIMARY KEY,
    slug               TEXT NOT NULL UNIQUE CHECK (length(slug) > 0 AND slug NOT GLOB '*[^a-z0-9-]*'),   -- 'olx-imoveis'
    vertical_id        INTEGER NOT NULL REFERENCES vertical(id),
    dominio_id         INTEGER NOT NULL REFERENCES dominio(id),
    nome               TEXT NOT NULL CHECK (length(trim(nome)) > 0),
    url_base           TEXT NOT NULL CHECK (url_base GLOB 'http://?*' OR url_base GLOB 'https://?*'),
    spec_arquivo       TEXT NOT NULL CHECK (length(spec_arquivo) > 0 AND spec_arquivo NOT GLOB '/*' AND spec_arquivo NOT GLOB '?:*'),  -- caminho do YAML RELATIVO a pasta de specs (nao depende da maquina)
    spec_hash          TEXT NOT NULL CHECK (length(spec_hash) = 64 AND spec_hash NOT GLOB '*[^0-9a-f]*'),     -- sha256 (hex minusculo) do YAML; muda => a plataforma atualiza e registra
    robots_policy      TEXT NOT NULL DEFAULT 'strict' CHECK (robots_policy IN ('strict','ignore')),
    spec_verificada_em TEXT CHECK (spec_verificada_em IS NULL OR (spec_verificada_em GLOB '????-??-??' AND date(spec_verificada_em) = spec_verificada_em)),  -- last_verified da spec
    ativa              INTEGER NOT NULL DEFAULT 1 CHECK (ativa IN (0,1)),
    criado_em          TEXT NOT NULL  CHECK (criado_em IS NULL OR (criado_em GLOB '????-??-??T??:??:??Z' AND strftime('%Y-%m-%dT%H:%M:%SZ', criado_em) = criado_em)),
    atualizado_em      TEXT NOT NULL  CHECK (atualizado_em IS NULL OR (atualizado_em GLOB '????-??-??T??:??:??Z' AND strftime('%Y-%m-%dT%H:%M:%SZ', atualizado_em) = atualizado_em))
) STRICT;
CREATE INDEX idx_fonte_vertical ON fonte(vertical_id);
CREATE INDEX idx_fonte_dominio  ON fonte(dominio_id);

-- Estado de saude (muda a cada execucao; separado do catalogo, que so muda quando a spec muda).
CREATE TABLE fonte_saude (
    fonte_id        INTEGER PRIMARY KEY REFERENCES fonte(id) ON DELETE CASCADE,
    estado          TEXT NOT NULL DEFAULT 'fechado' CHECK (estado IN ('fechado','aberto','meio_aberto')),
    falhas_json     TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(falhas_json) AND json_type(falhas_json) = 'object'),  -- {"blocked": 1}
    aberturas       INTEGER NOT NULL DEFAULT 0 CHECK (aberturas >= 0),   -- define a pausa: 30 min dobrando ate 6 h
    aberto_ate      TEXT  CHECK (aberto_ate IS NULL OR (aberto_ate GLOB '????-??-??T??:??:??Z' AND strftime('%Y-%m-%dT%H:%M:%SZ', aberto_ate) = aberto_ate)),
    ultimo_tipo     TEXT CHECK (ultimo_tipo IS NULL OR ultimo_tipo IN
                        ('ok','network','rate_limited','blocked','server_error','client_error','unexpected_redirect','payload_missing','layout_broken')),
    ultimo_ok_em    TEXT  CHECK (ultimo_ok_em IS NULL OR (ultimo_ok_em GLOB '????-??-??T??:??:??Z' AND strftime('%Y-%m-%dT%H:%M:%SZ', ultimo_ok_em) = ultimo_ok_em)),
    ultima_falha_em TEXT  CHECK (ultima_falha_em IS NULL OR (ultima_falha_em GLOB '????-??-??T??:??:??Z' AND strftime('%Y-%m-%dT%H:%M:%SZ', ultima_falha_em) = ultima_falha_em)),
    atualizado_em   TEXT NOT NULL  CHECK (atualizado_em IS NULL OR (atualizado_em GLOB '????-??-??T??:??:??Z' AND strftime('%Y-%m-%dT%H:%M:%SZ', atualizado_em) = atualizado_em)),
    CHECK (estado <> 'aberto' OR aberto_ate IS NOT NULL)
) STRICT;

CREATE TABLE requisicao_log (        -- insumo da calibracao (S2); reter 30 dias
    id            INTEGER PRIMARY KEY,
    em            TEXT NOT NULL  CHECK (em IS NULL OR (em GLOB '????-??-??T??:??:??Z' AND strftime('%Y-%m-%dT%H:%M:%SZ', em) = em)),
    fonte_id      INTEGER NOT NULL REFERENCES fonte(id) ON DELETE CASCADE,
    status_http   INTEGER CHECK (status_http IS NULL OR status_http BETWEEN 100 AND 599),
    tipo          TEXT NOT NULL CHECK (tipo IN
                        ('ok','network','rate_limited','blocked','server_error','client_error','unexpected_redirect','payload_missing','layout_broken')),
    duracao_ms    INTEGER CHECK (duracao_ms IS NULL OR duracao_ms >= 0),
    bytes         INTEGER CHECK (bytes IS NULL OR bytes >= 0),
    tentativa     INTEGER NOT NULL CHECK (tentativa >= 1),
    espera_s      REAL CHECK (espera_s IS NULL OR espera_s >= 0),
    multiplicador REAL CHECK (multiplicador IS NULL OR multiplicador > 0)
) STRICT;
CREATE INDEX idx_requisicao_log_em ON requisicao_log(em);
CREATE INDEX idx_requisicao_log_fonte ON requisicao_log(fonte_id, em DESC);

-- Lookup da vertical imoveis (D37). Enum fechado da vertical; o mapa texto-da-fonte -> slug mora na spec da fonte.
-- Conjunto que pode crescer (mais tipos) = INSERT numa migracao, sem recriar tabela.
CREATE TABLE tipo_imovel (
    id   INTEGER PRIMARY KEY,
    slug TEXT NOT NULL UNIQUE CHECK (length(slug) > 0 AND slug NOT GLOB '*[^a-z0-9-]*'),
    nome TEXT NOT NULL
) STRICT;
INSERT INTO tipo_imovel (id, slug, nome) VALUES
    (1,'apartamento','Apartamento'), (2,'casa','Casa'), (3,'terreno','Terreno'), (4,'comercial','Comercial'), (5,'outro','Outro');

-- ---------------------------------------------------------------------------------------------
-- Monitoramento: busca salva. Parametros de busca ficam em JSON validado pelo Pydantic da vertical
-- (substitui monitoramento_parametro do Busca-rodas: marca/modelo/ano_min/ano_max).
-- ---------------------------------------------------------------------------------------------
CREATE TABLE monitoramento (
    id                  INTEGER PRIMARY KEY,
    vertical_id         INTEGER NOT NULL REFERENCES vertical(id),
    titulo              TEXT NOT NULL CHECK (length(trim(titulo)) > 0),
    estado              TEXT NOT NULL DEFAULT 'ativo' CHECK (estado IN ('ativo','pausado','arquivado')),
    frequencia_min      INTEGER NOT NULL CHECK (frequencia_min BETWEEN 5 AND 10080),   -- minutos; presets da tela ('30m','1h','diario'=1440) sao da UI
    hora_diario_min     INTEGER CHECK (hora_diario_min IS NULL OR hora_diario_min BETWEEN 0 AND 1439),   -- minutos desde 00:00 (UTC); a tela converte para HH:MM (D38)
    notificar           INTEGER NOT NULL DEFAULT 1 CHECK (notificar IN (0,1)),
    parametros_json     TEXT NOT NULL CHECK (json_valid(parametros_json) AND json_type(parametros_json) = 'object'),
    parametros_versao   INTEGER NOT NULL DEFAULT 1,             -- versao do schema do JSON (migra-se em codigo)
    opcoes_json         TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(opcoes_json) AND json_type(opcoes_json) = 'object'),
                                                                -- ex.: {"queda_min_cent":100,"sumico_apos":3}
    referencia_cidade   TEXT,                                   -- I11: cidade de referencia p/ distancia
    referencia_uf       TEXT CHECK (referencia_uf IS NULL OR referencia_uf GLOB '[A-Z][A-Z]'),
    ultima_execucao_em  TEXT CHECK (ultima_execucao_em IS NULL OR (ultima_execucao_em GLOB '????-??-??T??:??:??Z' AND strftime('%Y-%m-%dT%H:%M:%SZ', ultima_execucao_em) = ultima_execucao_em)),
    ultima_falha_em     TEXT CHECK (ultima_falha_em IS NULL OR (ultima_falha_em GLOB '????-??-??T??:??:??Z' AND strftime('%Y-%m-%dT%H:%M:%SZ', ultima_falha_em) = ultima_falha_em)),
    ultima_falha_msg    TEXT,
    criado_em           TEXT NOT NULL CHECK (criado_em IS NULL OR (criado_em GLOB '????-??-??T??:??:??Z' AND strftime('%Y-%m-%dT%H:%M:%SZ', criado_em) = criado_em)),
    atualizado_em       TEXT NOT NULL CHECK (atualizado_em IS NULL OR (atualizado_em GLOB '????-??-??T??:??:??Z' AND strftime('%Y-%m-%dT%H:%M:%SZ', atualizado_em) = atualizado_em)),
    CHECK (frequencia_min <> 1440 OR hora_diario_min IS NOT NULL)
) STRICT;
-- Fontes escolhidas (I10). SEM linhas = todas as fontes da vertical do monitoramento.
CREATE TABLE monitoramento_fonte (
    monitoramento_id INTEGER NOT NULL REFERENCES monitoramento(id) ON DELETE CASCADE,
    fonte_id         INTEGER NOT NULL REFERENCES fonte(id),
    PRIMARY KEY (monitoramento_id, fonte_id)
) STRICT, WITHOUT ROWID;
CREATE INDEX idx_monitoramento_fonte_fonte ON monitoramento_fonte(fonte_id);
-- I10: um monitoramento so consulta fontes da PROPRIA vertical. O SQLite nao tem CHECK entre tabelas: gatilhos.
CREATE TRIGGER tg_monfonte_vertical_ins BEFORE INSERT ON monitoramento_fonte
BEGIN
    SELECT RAISE(ABORT, 'fonte de outra vertical que a do monitoramento')
    WHERE (SELECT vertical_id FROM monitoramento WHERE id = NEW.monitoramento_id) IS NOT (SELECT vertical_id FROM fonte WHERE id = NEW.fonte_id);
END;
CREATE TRIGGER tg_monfonte_vertical_upd BEFORE UPDATE OF monitoramento_id, fonte_id ON monitoramento_fonte
BEGIN
    SELECT RAISE(ABORT, 'fonte de outra vertical que a do monitoramento')
    WHERE (SELECT vertical_id FROM monitoramento WHERE id = NEW.monitoramento_id) IS NOT (SELECT vertical_id FROM fonte WHERE id = NEW.fonte_id);
END;
CREATE TRIGGER tg_fonte_vertical_upd BEFORE UPDATE OF vertical_id ON fonte
BEGIN
    SELECT RAISE(ABORT, 'fonte ligada a monitoramento de outra vertical')
    WHERE EXISTS (SELECT 1 FROM monitoramento_fonte mf JOIN monitoramento m ON m.id = mf.monitoramento_id
                  WHERE mf.fonte_id = OLD.id AND m.vertical_id <> NEW.vertical_id);
END;
CREATE TRIGGER tg_monitoramento_vertical_upd BEFORE UPDATE OF vertical_id ON monitoramento
BEGIN
    SELECT RAISE(ABORT, 'monitoramento com fonte de outra vertical')
    WHERE EXISTS (SELECT 1 FROM monitoramento_fonte mf JOIN fonte f ON f.id = mf.fonte_id
                  WHERE mf.monitoramento_id = OLD.id AND f.vertical_id <> NEW.vertical_id);
END;

-- ---------------------------------------------------------------------------------------------
-- Verificacao: uma execucao (busca + persistencia) de um monitoramento.
-- status: ok = todas as paginas previstas buscadas e sem bloqueio (so ela conta p/ "sumiu");
--         parcial = parou antes (max_pages, erro numa pagina); falha = nada utilizavel;
--         (nota 2026-12-11, D97: parar por max_pages NAO e parcial; ok/ok_empty_* -> ok, partial -> parcial,
--          failed -> falha, skipped_* -> pulada)
--         chave_estado: lista dos 13 campos da D99, nao 'todos menos as flags'.
--         Origem historica: a copia que vale para o banco fica em platform/src/scraper_platform/migrations (D103).
--         pulada = nem tentou (disjuntor aberto ou orcamento esgotado, S2); nunca conta como 'ok' (S2-6).
-- baseline = 1 nas execucoes ate a primeira 'ok' do monitoramento: povoam a base sem gerar novidade.
-- ---------------------------------------------------------------------------------------------
CREATE TABLE verificacao (
    id                INTEGER PRIMARY KEY,
    monitoramento_id  INTEGER NOT NULL REFERENCES monitoramento(id) ON DELETE CASCADE,
    origem            TEXT NOT NULL DEFAULT 'agendada' CHECK (origem IN ('agendada','manual')),
    status            TEXT NOT NULL CHECK (status IN ('ok','parcial','falha','pulada')),
    baseline          INTEGER NOT NULL DEFAULT 0 CHECK (baseline IN (0,1)),
    iniciada_em       TEXT NOT NULL CHECK (iniciada_em IS NULL OR (iniciada_em GLOB '????-??-??T??:??:??Z' AND strftime('%Y-%m-%dT%H:%M:%SZ', iniciada_em) = iniciada_em)),
    finalizada_em     TEXT CHECK (finalizada_em IS NULL OR (finalizada_em GLOB '????-??-??T??:??:??Z' AND strftime('%Y-%m-%dT%H:%M:%SZ', finalizada_em) = finalizada_em)),
    paginas           INTEGER NOT NULL DEFAULT 0 CHECK (paginas >= 0),
    itens_brutos      INTEGER NOT NULL DEFAULT 0 CHECK (itens_brutos >= 0),
    itens_validos     INTEGER NOT NULL DEFAULT 0 CHECK (itens_validos >= 0),               -- depois de descartar publicidade etc.
    itens_filtrados   INTEGER NOT NULL DEFAULT 0 CHECK (itens_filtrados >= 0),               -- descartados pelo filtro pos-extracao (D20)
    novos             INTEGER NOT NULL DEFAULT 0 CHECK (novos >= 0),
    quedas            INTEGER NOT NULL DEFAULT 0 CHECK (quedas >= 0),
    reaparecidos      INTEGER NOT NULL DEFAULT 0 CHECK (reaparecidos >= 0),
    estatisticas_json TEXT CHECK (estatisticas_json IS NULL OR json_valid(estatisticas_json)),
    erro              TEXT
) STRICT;
-- consulta: ultima verificacao ok / contagem de ok apos id X (sumico) / listagem do historico
CREATE INDEX idx_verificacao_mon ON verificacao(monitoramento_id, id DESC);

-- ---------------------------------------------------------------------------------------------
-- Anuncio: identidade estavel pela fonte: (fonte_id, codigo_na_fonte). A vertical vem de fonte.vertical_id.
-- link NAO e identidade: pode mudar (slug do titulo) e e atualizado no lugar.
-- Sem favorito/excluido globais (legado do Busca-rodas): marcacoes so em marca_anuncio.
-- ---------------------------------------------------------------------------------------------
CREATE TABLE anuncio (
    id                  INTEGER PRIMARY KEY,
    fonte_id            INTEGER NOT NULL REFERENCES fonte(id),
    codigo_na_fonte     TEXT NOT NULL,                          -- listId da OLX (TEXT: nao assume numerico)
    link                TEXT NOT NULL,
    titulo              TEXT NOT NULL,                          -- so exibicao (D18: nunca fonte de dado)
    imagem              TEXT,
    chave_similaridade  TEXT,                                   -- RESERVADO p/ dedupe entre fontes; nao usado no MVP
    primeira_vez        TEXT NOT NULL CHECK (primeira_vez IS NULL OR (primeira_vez GLOB '????-??-??T??:??:??Z' AND strftime('%Y-%m-%dT%H:%M:%SZ', primeira_vez) = primeira_vez)),
    ultimo_visto        TEXT NOT NULL CHECK (ultimo_visto IS NULL OR (ultimo_visto GLOB '????-??-??T??:??:??Z' AND strftime('%Y-%m-%dT%H:%M:%SZ', ultimo_visto) = ultimo_visto)),
    UNIQUE (fonte_id, codigo_na_fonte)                          -- identidade; atende o upsert por item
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
    vigente_desde             TEXT NOT NULL CHECK (vigente_desde IS NULL OR (vigente_desde GLOB '????-??-??T??:??:??Z' AND strftime('%Y-%m-%dT%H:%M:%SZ', vigente_desde) = vigente_desde)),
    visto_ate                 TEXT NOT NULL CHECK (visto_ate IS NULL OR (visto_ate GLOB '????-??-??T??:??:??Z' AND strftime('%Y-%m-%dT%H:%M:%SZ', visto_ate) = visto_ate)),                    -- ultima observacao deste estado
    substituida_em            TEXT CHECK (substituida_em IS NULL OR (substituida_em GLOB '????-??-??T??:??:??Z' AND strftime('%Y-%m-%dT%H:%M:%SZ', substituida_em) = substituida_em)),                             -- NULL = corrente
    -- finalidade e preco (D19, D32): vem do listingCategoryId; venda e aluguel no mesmo item sao DOIS anuncios
    finalidade                TEXT CHECK (finalidade IN ('venda','aluguel')),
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
    tipo_imovel_id            INTEGER REFERENCES tipo_imovel(id),
    area_m2                   REAL CHECK (area_m2 IS NULL OR area_m2 >= 0),
    quartos                   INTEGER CHECK (quartos   IS NULL OR quartos   >= 0),
    banheiros                 INTEGER CHECK (banheiros IS NULL OR banheiros >= 0),
    vagas                     INTEGER CHECK (vagas     IS NULL OR vagas     >= 0),
    -- localizacao estruturada (D20 filtra por estes campos)
    uf                        TEXT CHECK (uf IS NULL OR uf GLOB '[A-Z][A-Z]'),
    cidade                    TEXT,
    bairro                    TEXT,
    localizacao_texto         TEXT,
    -- flags da fonte (ultima observacao); destaque nao e novidade
    destaque_fonte            INTEGER NOT NULL DEFAULT 0 CHECK (destaque_fonte IN (0,1)),        -- isFeatured
    destaque_imobiliario      INTEGER NOT NULL DEFAULT 0 CHECK (destaque_imobiliario IN (0,1)),  -- hasRealEstateHighlight
    fixado_topo               INTEGER NOT NULL DEFAULT 0 CHECK (fixado_topo IN (0,1)),           -- fixedOnTop
    profissional              INTEGER CHECK (profissional IS NULL OR profissional IN (0,1)),
    anunciado_em              TEXT CHECK (anunciado_em IS NULL OR (anunciado_em GLOB '????-??-??T??:??:??Z' AND strftime('%Y-%m-%dT%H:%M:%SZ', anunciado_em) = anunciado_em)), -- data que a fonte informa para o anuncio; na OLX e a da ultima renovacao (D40)
    atributos_json            TEXT CHECK (atributos_json IS NULL OR json_valid(atributos_json)),   -- extras sem coluna
    chave_estado              TEXT NOT NULL,                    -- JSON canonico dos campos acima (sem flags)
    -- finalidade coerente com os precos. COALESCE: CHECK com NULL passaria silenciosamente
    CHECK (preco_venda_cent   IS NULL OR COALESCE(finalidade = 'venda',   0)),
    CHECK (preco_aluguel_cent IS NULL OR COALESCE(finalidade = 'aluguel', 0)),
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
CREATE INDEX idx_oferta_corrente_tipo ON oferta(tipo_imovel_id) WHERE substituida_em IS NULL;

-- ---------------------------------------------------------------------------------------------
-- Presenca: o anuncio ja apareceu neste monitoramento. Define a lista, a novidade e o "visto por ultimo".
-- ultima_oferta_id = estado que ESTE monitoramento viu por ultimo: base da deteccao de queda de preco
-- (cada monitoramento recebe a sua queda, mesmo que outro tenha visto a mudanca antes).
-- ---------------------------------------------------------------------------------------------
CREATE TABLE presenca (
    monitoramento_id       INTEGER NOT NULL REFERENCES monitoramento(id) ON DELETE CASCADE,
    anuncio_id             INTEGER NOT NULL REFERENCES anuncio(id) ON DELETE CASCADE,
    primeira_vez           TEXT NOT NULL CHECK (primeira_vez IS NULL OR (primeira_vez GLOB '????-??-??T??:??:??Z' AND strftime('%Y-%m-%dT%H:%M:%SZ', primeira_vez) = primeira_vez)),
    ultima_vez             TEXT NOT NULL CHECK (ultima_vez IS NULL OR (ultima_vez GLOB '????-??-??T??:??:??Z' AND strftime('%Y-%m-%dT%H:%M:%SZ', ultima_vez) = ultima_vez)),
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
    favorito_em      TEXT CHECK (favorito_em IS NULL OR (favorito_em GLOB '????-??-??T??:??:??Z' AND strftime('%Y-%m-%dT%H:%M:%SZ', favorito_em) = favorito_em)),
    excluido         INTEGER NOT NULL DEFAULT 0 CHECK (excluido IN (0,1)),
    excluido_em      TEXT CHECK (excluido_em IS NULL OR (excluido_em GLOB '????-??-??T??:??:??Z' AND strftime('%Y-%m-%dT%H:%M:%SZ', excluido_em) = excluido_em)),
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
    criado_em        TEXT NOT NULL CHECK (criado_em IS NULL OR (criado_em GLOB '????-??-??T??:??:??Z' AND strftime('%Y-%m-%dT%H:%M:%SZ', criado_em) = criado_em)),
    vista_em         TEXT CHECK (vista_em IS NULL OR (vista_em GLOB '????-??-??T??:??:??Z' AND strftime('%Y-%m-%dT%H:%M:%SZ', vista_em) = vista_em)),
    notificado_em    TEXT CHECK (notificado_em IS NULL OR (notificado_em GLOB '????-??-??T??:??:??Z' AND strftime('%Y-%m-%dT%H:%M:%SZ', notificado_em) = notificado_em)),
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
    criada_em             TEXT NOT NULL CHECK (criada_em IS NULL OR (criada_em GLOB '????-??-??T??:??:??Z' AND strftime('%Y-%m-%dT%H:%M:%SZ', criada_em) = criada_em)),
    ultimo_envio_ok_em    TEXT CHECK (ultimo_envio_ok_em IS NULL OR (ultimo_envio_ok_em GLOB '????-??-??T??:??:??Z' AND strftime('%Y-%m-%dT%H:%M:%SZ', ultimo_envio_ok_em) = ultimo_envio_ok_em))
) STRICT;
