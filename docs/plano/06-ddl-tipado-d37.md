# DDL tipado (D37): catálogo de vertical e fonte, saúde da fonte e enums (2026-12-05)

Revisão do DDL do S3 (`04-estudo-modelo-de-dados-sqlite.md`) a pedido do usuário: tipar mais forte a fonte e as verticais, em vez de colunas `TEXT` soltas. Substitui a proposta anterior só de saúde da fonte e fecha a divergência S2/S3/S4. **Decidida em 2026-12-07 (D37), com os ajustes da D38 abaixo.**

Arquivos em `ddl-v2/`: `migrations/0001_inicial.sql` (DDL), `repo.py` (regras de referência), `verificar.py` (99 verificações, as do S3 adaptadas), `verificar_tipagem.py` (32 verificações novas), `gerar_ddl.py` (gera o DDL novo a partir do S3, para revisão do que mudou) e `old_0001.sql` (DDL do S3).

## O que mudou

| Antes (S3) | Agora (D37) | Por quê |
| --- | --- | --- |
| `anuncio.fonte TEXT`, `anuncio.vertical TEXT` | `anuncio.fonte_id` (chave estrangeira); a vertical vem de `fonte.vertical_id`. O `listId` passa a se chamar `codigo_na_fonte` | slug digitado errado vira erro do banco; vertical não pode divergir da fonte |
| `monitoramento.vertical TEXT` | `vertical_id` (chave estrangeira) | idem |
| `monitoramento.fontes_json` | tabela `monitoramento_fonte`; sem linhas = todas as fontes da vertical (I10) | referência a fonte checada pelo banco |
| `monitoramento.frequencia TEXT` ('1h', 'diario') | `frequencia_min INTEGER` (5 a 10080); diário = 1440 e exige `hora_diario` | tipo numérico; os presets ficam na tela |
| `oferta.tipo_imovel TEXT` (texto livre da OLX) | `oferta.tipo_imovel_id` → tabela `tipo_imovel` (apartamento, casa, terreno, comercial, outro) | filtro e índice por inteiro; o mapa texto da fonte → enum mora na spec |
| `oferta.finalidade` com `'ambas'` | só `'venda'` e `'aluguel'` (D32); o preço da outra finalidade é descartado | decisão D32 |
| `verificacao.status` ok/parcial/falha | acrescenta `'pulada'` (disjuntor aberto ou orçamento esgotado; nunca conta como `ok`, S2-6) | S2 |
| datas `TEXT` sem conferência | `CHECK` de formato (`AAAA-MM-DDTHH:MM:SSZ`) e de validade (ida e volta por `strftime`: 31 de fevereiro é rejeitado) em todas as colunas de data | `datetime()` sozinho não serve: o SQLite normaliza 31/02 para 03/03 |
| `uf TEXT` com `length = 2` | `GLOB '[A-Z][A-Z]'` | só duas maiúsculas |

## Tabelas novas

- **`vertical`**: `slug`, `nome`, `schema_versao`, `schema_hash`. É onde vive a informação de **schema**: a versão e o hash do arquivo de schema da vertical (campos, tipos, enums).
- **`dominio`**: `host`, `multiplicador`, `proxima_em`, `sequencia_ok`. Absorve o `domain_pacing` do S2. O espaçamento é por domínio, e várias fontes podem dividir um (por exemplo, dois portais do mesmo grupo).
- **`fonte`**: `slug`, `vertical_id`, `dominio_id`, `nome`, **`url_base`**, **`spec_arquivo`**, **`spec_hash`**, `robots_policy`, `spec_verificada_em` (o `last_verified` da spec), `ativa`. É onde vivem a **URL** e a ligação com a **spec e o schema** (pela vertical).
- **`fonte_saude`**: estado do disjuntor por fonte (substitui `source_health` do S2 e `fonte_estado` do S4). Separada de `fonte` porque muda a cada execução, enquanto `fonte` só muda quando a spec muda.
- **`requisicao_log`**: insumo de calibração do S2, retenção de 30 dias. `tipo` segue a taxonomia de 8 falhas mais `ok`.
- **`tipo_imovel`**: lookup da vertical imóveis, semeado na migração.
- **`monitoramento_fonte`**: fontes escolhidas por monitoramento.

## Regras

- **O arquivo continua sendo a fonte de verdade.** O YAML da fonte e o schema da vertical mandam. O banco guarda um espelho (`sincronizar_catalogo` faz o upsert na subida do servidor), o hash para detectar mudança e as chaves para a integridade. Hash novo atualiza a linha e `atualizado_em`.
- **Fonte fora do catálogo é erro.** `registrar_verificacao` falha, sem criar anúncio solto.
- **Enum fechado do código = `CHECK` + `StrEnum`.** Conjuntos que o código controla (`estado`, `status`, `finalidade`, tipos de falha) ficam em `CHECK (... IN (...))`. Um teste compara os valores do `CHECK` com o `StrEnum` do código, para não divergirem em silêncio.
- **Conjunto aberto = tabela de lookup.** Vertical, fonte, domínio e tipo de imóvel crescem com INSERT numa migração, sem recriar tabela (mudar um `CHECK` no SQLite exige recriar a tabela).
- **Tipo do imóvel na spec.** O mapa fica na spec da fonte (`enum`, `enum_default`, `raw_field` em `poc2/olx-imoveis.yaml`). O texto original ("Venda - apartamento padrão") sai da spec como `tipo_imovel_bruto`, e o `repo.py` o grava em `oferta.atributos_json` (D39). Texto que não casa vira `outro`, contado no relatório. Item sem tipo na fonte fica `NULL`, sem chute.
- **Fica na plataforma.** O motor não ganha tipo nenhum (M13). A tabela `tipo_imovel` é da vertical imóveis; uma segunda vertical cria as suas (D34).
- **Retenção:** `requisicao_log` 30 dias, junto com a C11 (anúncios 365 dias, eventos 90 dias).

## O que a verificação cobre

- `verificar.py`: 99 de 99. São as 98 do S3 adaptadas mais a do tipo do imóvel. A finalidade mista virou "dois anúncios" (D32). Dos 450 itens das fixtures, o aluguel sem prefixo de tipo agora tem finalidade e preço.
- `verificar_tipagem.py`: 32 de 32. Rejeita data com offset, sem hora, impossível e texto solto. Rejeita frequência fora do intervalo, diário sem hora, UF minúscula, FK inexistente (vertical, fonte, tipo), slug, host, `url_base`, `spec_hash` e `robots_policy` inválidos, disjuntor aberto sem `aberto_ate`, tipo de falha fora da taxonomia, e paridade entre os `CHECK` e os enums.
- Rodado no SQLite 3.53 (mínimo exigido: 3.37, C12).

## Ajustes da D38 (2026-12-07)

Avaliação do DDL tipado (testes contra a migração) e correções:

| Achado | Correção |
| --- | --- |
| Monitoramento aceitava fonte de outra vertical (I10) | `monitoramento_fonte` ganhou 4 gatilhos: `INSERT`, `UPDATE` da linha e troca de `vertical_id` em `fonte` e em `monitoramento` |
| `hora_diario` aceitava `29:59` | Virou `hora_diario_min INTEGER` (0 a 1439), mesma unidade de `frequencia_min` |
| `url_base` aceitava `httpx://a` | `CHECK` exige `http://?*` ou `https://?*` |
| `spec_hash` e `schema_hash` só conferiam o tamanho | Também exigem hexadecimal minúsculo |
| `host` aceitava `a..b`; `spec_arquivo` guardava caminho da máquina | `host` sem `..` nem ponto nas pontas; `spec_arquivo` relativo (recusa `/...` e `C:...`) |
| Contadores de `verificacao` aceitavam negativos | `CHECK >= 0` |

Tipo de data e hora: `TIME`, `DATETIME` e `DATE` não existem em tabela `STRICT` (erro `unknown datatype`); sem `STRICT` viram afinidade e aceitam texto qualquer. Datas continuam `TEXT` ISO UTC com `Z` e `CHECK` (C9); a hora do dia é `INTEGER` em minutos.

Regra que o banco não garante: com mais de uma fonte por monitoramento, a verificação só é `ok` se todas as fontes terminaram bem (S2-6).

Verificação: `verificar.py` 101/101 (inclui 2 da D39); `verificar_tipagem.py` 51/51 (19 testes novos). O `gerar_ddl.py` gerou a primeira versão e **não** reflete os ajustes da D38: a fonte de verdade é `migrations/0001_inicial.sql`.

## Fora desta proposta

- Gerar o DDL das verticais a partir do schema (abstração sem segundo caso real; D34).
- `--state-file` da CLI (segue em aberto; a CLI usa memória).
- Mapa de tipo para terrenos e comercial: só vale depois da rodada autorizada de requisições (as fixtures só têm apartamento e casa).

## Decisão

Aprovado como o DDL do MVP (D37, ajustado pela D38): catálogo com `vertical`, `dominio` e `fonte`; saúde em `fonte_saude` e `requisicao_log`; `tipo_imovel` como enum com FK; datas conferidas pelo banco; frequência e hora do dia em minutos.
