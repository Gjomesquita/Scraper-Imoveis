# D120: A busca é por cidades, de qualquer UF

- Data: 2026-12-12
- Estado: Decidido

## Contexto

Na D119, `cidades` virou uma lista de nomes de município de **uma** UF (`uf`). O autor apontou que a busca de imóvel é dirigida por cidade, não por estado, e que as cidades de interesse podem estar em UFs diferentes (regiões de divisa). A UF só serve para achar a cidade no formulário.

A OLX só filtra por estado na URL usada hoje (D20, D50; a URL por cidade segue em verificação, D119 item 5). Cada UF pedida é uma busca a mais por tipo de imóvel, de até 3 páginas (D81). O orçamento por execução é de 12 requisições (valor inicial da D35, sem ajuste na spec da OLX) e o tempo máximo da execução é de 300 s. Uma execução cortada é parcial e nunca marca sumiço (D35).

## Decisão

1. **Parâmetro `cidades` com UF.** Cada cidade é um objeto `{"uf": ..., "nome": ...}` (UF como na D23/D77: duas letras, guardada em maiúsculas, uma das 27; nome como hoje). A lista é **obrigatória, com pelo menos uma cidade**; pares repetidos (mesma UF e mesmo nome normalizado) são recusados. O parâmetro `uf` sai do objeto de parâmetros. `bairros` não muda e vale para qualquer das cidades.
2. **Filtro por cidade e UF juntas.** O filtro depois da extração (D50) aceita a oferta cujo par (UF, cidade normalizada) está na lista. Oferta sem UF ou sem cidade é descartada (`sem_cidade`); par fora da lista, `cidade_diferente`.
3. **Uma busca por UF distinta.** Enquanto a URL por cidade não for verificada, a run faz uma busca por combinação de tipo de imóvel e UF distinta das cidades (UFs na ordem da primeira aparição).
   - Engine: `search.expand` aceita um nome ou uma lista de nomes de parâmetro; com lista, as buscas são o produto das listas, na ordem dada. `expand_paths` continua por valor (D94); no máximo um dos parâmetros de `expand` pode ter caminho próprio (a spec que viola isso é recusada).
   - Engine: a vertical pode registrar uma função `params_da_busca` (parâmetros validados → parâmetros para montar a URL), aplicada depois da validação e antes de montar as buscas. Os parâmetros validados que seguem para o pós-processamento não mudam.
   - Imóveis: `params_da_busca` devolve os parâmetros com `uf` = lista das UFs distintas de `cidades`; a spec da OLX usa `expand: [tipos, uf]`.
4. **Orçamento da OLX.** Na spec da OLX: `max_requests_per_run` 18 (duas UFs com os três tipos, 3 páginas cada), `min_delay_s` 12 (variação de 0 a 4 s mantida) e `max_run_s` 420 (18 requisições a até 16 s de espera mais a latência passam dos 300 s). `max_requests_per_hour` continua 90.
5. **Recusa do que não cabe.** Ao criar ou alterar um monitoramento e na busca avulsa, a plataforma recusa (422) os parâmetros cujas buscas × páginas passam de `max_requests_per_run` da fonte, com mensagem que sugere dividir em mais de um monitoramento. Assim nenhuma execução agendada nasce condenada a ser parcial.
6. **`x-ui`: widget `municipio` em lista de objetos.** O widget `municipio` numa propriedade `array` de objetos `{uf, nome}`, sem `uf_campo`, é a escolha múltipla de municípios de qualquer UF: o próprio widget tem uma escolha de UF auxiliar (não enviada) que filtra a busca do município; as cidades escolhidas aparecem com a UF e trocar a UF auxiliar não as apaga. A forma da D119 item 3 (lista de nomes com `uf_campo`) deixa de existir; a forma simples da D116 (um município com `uf_campo`) continua no contrato.

## Consequências

- Substitui a D119 itens 2 e 3; ajusta a D77 (`uf` sai, `cidades` muda de forma e fica obrigatória), a D80 e a D94 (`expand` com lista), a D116 (item 6 acima) e os valores iniciais da D35 para a OLX.
- Cada UF a mais multiplica as buscas: com o teto de 18, cabem uma UF com os três tipos, duas UFs com os três tipos, ou três UFs com até dois tipos. Mais que isso é recusado (item 5).
- Uma execução fica mais lenta (até cerca de 5 min com 18 requisições) e o limite de 90 por hora por fonte é atingido com menos execuções.
- Monitoramentos gravados no formato anterior deixam de validar; só existem em bancos de teste.
- Quando a URL por cidade for verificada, a busca passa a ser por cidade; o formato de `cidades` já traz a UF de cada uma.

> **Nota (2026-12-13, D121):** o item 3 (uma busca por UF) foi substituído pela busca por cidade na URL; nos itens 4 e 5, a conta usa 2 páginas por busca.
