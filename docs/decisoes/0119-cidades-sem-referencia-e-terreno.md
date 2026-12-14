# D119: Várias cidades, sem cidade de referência, terreno visível

- Data: 2026-12-12
- Estado: Decidido

## Contexto

Testando o app, o autor apontou três ajustes:

- a cidade de referência e a cor de distância vieram do Busca-rodas (carros, comprados longe); para imóvel não fazem sentido, porque a busca já é no lugar para onde a pessoa quer se mudar;
- a região do autor tem várias cidades de interesse, e o parâmetro `cidade` aceita uma só;
- a opção "Terreno" só aparece depois de escolher "Compra", e a finalidade fica abaixo no formulário, o que esconde a opção.

A OLX não filtra por cidade na URL usada hoje: cada busca cobre o estado inteiro, até 3 páginas, e a cidade é filtrada depois da extração (D20, D50; estudo S1, `02`, 1.2 a 1.6). A URL por cidade (`.../estado-{uf}/{macro}[/{sub}]/{cidade}`) existe no rodapé da OLX, mas nunca foi verificada.

## Decisão

1. **Sem cidade de referência.** Sai do formulário, da API (entrada e saída) e do front; saem também a cor de distância e o filtro de distância. As colunas `monitoramento.referencia_cidade` e `referencia_uf` ficam no banco, sem uso, sem migração nova. A tabela de municípios do front continua, para a escolha de cidades.
2. **Várias cidades.** O parâmetro `cidade` de imóveis vira **`cidades`**: lista de nomes de município da UF, opcional. O filtro depois da extração (D50) aceita a oferta cuja cidade, normalizada, está na lista. Uma oferta sem cidade é descartada quando a lista não está vazia (como hoje).
3. **Widget `municipio` em lista.** Na D116, o widget `municipio` numa propriedade `array` é escolha múltipla de municípios filtrada pela UF de `uf_campo`.
4. **Terreno visível.** A finalidade vem primeiro no formulário; a opção "Terreno" aparece sempre. Marcar uma opção cujo `so_com` não está satisfeito ajusta as propriedades citadas (marcar "Terreno" escolhe "Compra"). O servidor continua recusando terreno com aluguel (D92).
5. **URL por cidade fica em verificação.** O autor confere no próprio navegador se a OLX respeita a URL de uma cidade (sem requisição automatizada). Até lá, `cidades` só filtra depois da extração, com a cobertura limitada que isso implica.

## Consequências

- Substitui a D115 item 6 (cor de distância) e a parte de distância da D114 item 2; ajusta a D50, a D77 (`cidade` → `cidades`) e a D116 (item 3 acima).
- Monitoramentos já gravados com `cidade` deixam de validar; não há dados reais ainda (só bancos de teste).

> **Nota (2026-12-12, D120):** os itens 2 e 3 foram substituídos pela D120 (cidades de qualquer UF, cada uma com a sua UF).

> **Nota (2026-12-13, D121):** o item 5 foi encerrado: a URL por cidade foi verificada em 2026-12-12 e a busca passa a ser por cidade.
