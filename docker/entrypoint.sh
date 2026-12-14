#!/bin/sh
# Sem argumentos: aplica as migrações, sincroniza o catálogo e sobe a API com o agendador,
# num processo só (D125 item 3; D107, D111). Com argumentos: roda o comando do
# scraper-platform pedido, por exemplo `gerar-token` ou `gerar-vapid` (D125 item 7).
set -e
if [ "$#" -eq 0 ]; then
    scraper-platform migrar
    scraper-platform sincronizar
    exec scraper-platform servir
fi
exec scraper-platform "$@"
