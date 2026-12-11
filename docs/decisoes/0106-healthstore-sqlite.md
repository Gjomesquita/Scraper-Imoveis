# D106: `HealthStore` em SQLite na plataforma (S7)

- Data: 2026-12-11
- Estado: Decidido

## Contexto

A D70 deixou o engine com um `HealthStore` em memória e previu a implementação sobre SQLite na plataforma (ali dita "S6"; a D103 a adiou para a S7). A conferência dos docs para a S7 achou lacunas: o engine fixa `MemoriaHealthStore` em `executar_fonte`; a interface não recebe a fonte em `registra_requisicao`; a `Requisicao` não tem o instante; o banco guarda instantes com precisão de segundo e o engine usa epoch em `float`; e não estava dito quem grava as colunas do disjuntor em `fonte_saude` (o `HealthStore` durante a run ou o fim da run).

## Decisão

1. **Sem migração nova.** Ficam no banco, em `dominio`: `multiplicador`, `proxima_em` e `sequencia_ok`; em `fonte_saude`: `estado`, `falhas_json`, aberturas e `aberto_ate` do disjuntor.
2. **Instantes arredondados para cima** ao gravar (segundo inteiro, UTC `Z`). Arredondar para cima nunca encurta uma espera.
3. **Ficam só em memória**, refeitos ao reiniciar: o piso vindo do `Crawl-delay`, o `sondando` do meio-aberto e o cache do robots.
4. A linha de `dominio` é criada quando falta (o host da URL pedida, normalizado como na migração).
5. **Mudanças no engine:**
   - `Requisicao` ganha `em` (instante da requisição);
   - `registra_requisicao` passa a receber a fonte, além do domínio;
   - `executar_fonte` ganha o parâmetro `store` (padrão: `MemoriaHealthStore`, como hoje);
   - os tipos de saúde (`HealthStore`, `EstadoDisjuntor`, `EstadoPacer`, `RobotsEmCache` e afins) são exportados pela API pública;
   - `ESTADO_SAUDE` nas estatísticas passa a valer `sqlite` quando o store for o da plataforma.
6. **Dono das colunas.** O `HealthStore` da plataforma grava `requisicao_log` no momento de cada requisição (como, na D109) e é o único que escreve as colunas do disjuntor em `fonte_saude`. O fim da run grava só `ultimo_tipo`, `ultimo_ok_em` e `ultima_falha_em`.
7. `executar_monitoramento` repassa `relogio`, `rng` e `store` ao engine (pendência aprovada da S6).

## Consequências

- O estado de espaçamento e do disjuntor sobrevive ao reinício do processo, objetivo da D70.
- O SQLite não faz exclusão mútua entre processos; isso fica com a D107.
- O comentário da migração que diz que o disjuntor é por domínio está defasado: o disjuntor é por fonte (`fonte_saude`), o espaçamento é por domínio. A migração não é editada (o checksum mudaria); vale esta decisão.
- Complementa D69, D70, D101 e D104.
