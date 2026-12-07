# D43: Vite na versão mais atual, React e Mantine nas do Busca-rodas

- Data: 2026-12-07
- Estado: Decidido

## Contexto

A D33 manda portar o front primeiro com as versões atuais do Busca-rodas (React 18, Vite 4, Mantine 8) e deixar a subida para React 19, Vite 8 e Mantine 9 para depois. O Vite 4 é antigo para o Node 22 usado no projeto, e o esqueleto da S1 ainda não tem código portado que dependa dele.

## Decisão

Complementa a D33: o **Vite** entra na versão mais atual compatível com React 18 e Mantine 8. **React 18** e **Mantine 8** seguem como na D33.

## Consequências

- A subida para React 19 e Mantine 9 continua sendo tarefa separada, depois do front funcionando.
- As versões exatas resolvidas ficam no `web/package-lock.json`.
