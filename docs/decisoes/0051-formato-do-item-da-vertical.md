# D51: formato do item final da vertical de imóveis

- Data: 2026-12-07
- Estado: Decidido

## Contexto

O DDL (D37, D39) tem colunas próprias para alguns atributos e `atributos_json` para o resto. A saída do motor precisa ter um formato estável antes de a plataforma existir.

## Decisão

O item mantém `atributos` aninhado (condomínio, IPTU, área, quartos, banheiros, vagas, tipo do imóvel e o texto bruto). No nível de cima ficam a finalidade e os preços (`preco_venda`, `preco_aluguel`, `total_mensal`, `preco_anterior`), além dos campos da spec. Separar colunas de `atributos_json` é trabalho da plataforma (S6).

## Consequências

O JSONL do CLI (S4) sai nesse formato; a plataforma faz o mapeamento para a tabela `oferta`.
