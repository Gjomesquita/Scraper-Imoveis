# D98: Janela de resultados, novidade e sumiço

- Data: 2026-12-11
- Estado: Decidido

## Contexto

A busca padrão cobre 3 páginas × 50 anúncios, e a OLX tem centenas de milhares, sem ordenação (D79). O S3 (`04`, 2.6 e C6) supõe lista estável: um anúncio que desliza para a página 4 viraria "sumido", e um antigo que sobe por renovação viraria "novo".

## Decisão

1. **Sumiço é derivado por consulta** (`listar_sumidos(monitoramento, n)`), sem coluna nem evento. Um anúncio só conta como sumido nas verificações `ok` cuja busca cobriu o total (`stop_reason` `completed`); com `max_pages`, a ausência vale como "fora da janela" e não gera alerta nem texto de "removido".
2. `ok_empty_filtered` não conta para o sumiço quando a verificação anterior tinha itens (proteção contra mudança de formato da fonte que zere o filtro).
3. Mudança de `spec_hash` ou de `schema_hash` da fonte zera a contagem de ausências.
4. **`novo` com `renovado_ha_s > 0`** não gera notificação; o evento é gravado, e a interface pode mostrar "renovado".
5. A parada antecipada por "ids já conhecidos" (D81) fica fora da S6.

## Consequências

Complementa D36 e D81. O S3 já reconhece que o anúncio que sai do filtro de cidade ou bairro também aparece como ausente.
