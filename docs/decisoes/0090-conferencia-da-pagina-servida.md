# D90: Conferência da página servida pelo `canonicalUrl`

- Data: 2026-12-10
- Estado: Decidido

## Contexto

A D83 adiou a conferência de página. Na verificação de 2026-12-10, um slug de cidade inventado devolveu 200 com `canonicalUrl` `/imoveis/aluguel` e 581.602 anúncios: fallback silencioso para o Brasil inteiro.

## Decisão

Substitui a D83. A spec declara onde está a URL canônica no payload (por exemplo `extract.canonical_key: canonicalUrl`). Se o caminho canônico não for um prefixo coerente com o caminho pedido (sem a consulta), a página é erro do tipo `unexpected_redirect` (D69), conta no disjuntor e nunca vira resultado. Sem `canonical_key`, nada é conferido.

## Consequências

A D83 passa a `Substituído por D90`.
