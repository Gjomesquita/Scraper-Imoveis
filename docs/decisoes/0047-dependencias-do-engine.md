# D47: dependências de runtime do engine na S2

- Data: 2026-12-07
- Estado: Decidido

## Contexto

O rascunho do S4 listava `curl_cffi`, `jsonpath-ng`, `selectolax` e `typer` para o engine.

## Decisão

Na S2 o engine depende só de `pydantic>=2.14,<3` e `pyyaml>=6`. O acesso por caminho pontilhado é código próprio. O extrator CSS, o `curl_cffi` (S5) e o CLI (S4) entram só quando a fatia correspondente os exigir. `ruamel.yaml` só entra se o programa passar a reescrever specs (D14).

## Consequências

Menos superfície e instalação mais leve do engine isolado.
