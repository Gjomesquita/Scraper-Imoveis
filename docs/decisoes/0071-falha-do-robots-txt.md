# D71: Falha ao ler o robots.txt em `strict`

- Data: 2026-12-07
- Estado: Decidido

## Contexto

A D35 só diz que `strict` busca o robots.txt. O S2 (perguntas 5 e 6) propôs o comportamento em falha.

## Decisão

Em `strict`: robots.txt com 5xx ou erro de rede bloqueia a run (`failed`, sem buscar páginas); 403 conta como bloqueio (`blocked`, entra no disjuntor); outro 4xx libera tudo. A avaliação usa o user-agent `*`. `Crawl-delay` vira piso do atraso. Cache do robots.txt por até 24 h, em memória (D70). Em `ignore` nada é buscado e a escolha vai para o log a cada run (M14, D17).

## Consequências

A OLX segue `ignore` (D17).
