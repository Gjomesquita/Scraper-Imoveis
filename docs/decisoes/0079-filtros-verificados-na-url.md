# D79: Só filtros verificados vão para a URL

- Data: 2026-12-07
- Estado: Decidido (para terreno, substituído por D92)

## Contexto

O S1 (`02`, 5.3) só verificou `o=` e `ps`/`pe`; os formatos de `ros`, `bas`, `gsp`, `ss`, `se` e a ordenação (`sp` contra `sf`) não foram verificados. Terreno (1100) e comercial (1120) são categorias irmãs com payload não verificado (R3, R4).

## Decisão

Na S5b a URL leva só categoria (finalidade), tipo (apartamentos e casas), UF, faixa de preço (`ps`/`pe`) e página (`o`). Quartos, área e vagas mínimos viram **filtro depois da extração** na vertical, como cidade e bairro (D20, D50). Não há ordenação. Pedir `terreno` ou `comercial` é erro de uso com mensagem clara.

## Consequências

Cada filtro passa para a URL depois de verificado ao vivo (rodada autorizada).
