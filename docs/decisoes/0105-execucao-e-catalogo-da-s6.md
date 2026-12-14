# D105: Execução do monitoramento e sincronização do catálogo (S6)

- Data: 2026-12-11
- Estado: Decidido

## Contexto

A integração do motor com o banco deixou casos sem regra explícita.

## Decisão

1. `spec_hash` e `schema_hash` são SHA-256 do conteúdo com fim de linha normalizado (CRLF para LF), como o checksum do runner de migrações; o checkout no Windows não muda o hash.
2. A sincronização do catálogo nunca muda `fonte.ativa`: só a cria ativa na primeira vez. Ativar e desativar é uma operação própria do store.
3. A execução confere se o hash da spec e do `vertical.yaml` é igual ao do catálogo e falha (`CatalogoDesatualizadoError`) se a spec foi editada sem ressincronizar.
4. Exceção inesperada numa fonte derruba a verificação inteira (`falha`, com a causa registrada).
5. Sem fonte ativa, nenhuma verificação é gravada: a checagem acontece antes de `iniciar_verificacao`, e a exceção é levantada.
6. `tipo_imovel.nome` sai do slug com inicial maiúscula.

## Consequências

Complementa D98, D101 e D103.
