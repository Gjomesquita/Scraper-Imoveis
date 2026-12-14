# D115: Escopo e escolhas do front PWA mínimo (S9)

- Data: 2026-12-12
- Estado: Decidido

## Contexto

O `05` (fatia 9, issues 29 a 33) pede `TokenGate`, cliente da API, `SchemaForm`, lista e criação de monitoramento, lista de ofertas com cor de distância e PWA instalável. A D113 criou rotas pensando na S9. A issue 33 pede push, que a fatia 10 e a D112 deixam para a S10.

## Decisão

1. **Telas da S9:**
   - `TokenGate`: URL da API e token;
   - lista de monitoramentos; criação pelo schema da vertical; pausar, arquivar, excluir e "executar agora";
   - lista de ofertas com cor de distância; favorito e exclusão de oferta.
   
   Ficam para depois: sumidos, eventos, histórico de preço, edição completa do monitoramento e busca avulsa.
2. **Service worker** só faz precache do shell e deixa o app instalável. Não guarda em cache a API nem o `config.json`. Push e `notificationclick` são da S10.
3. **URL da API** na ordem do `05`: `localStorage` → `/config.json` → `VITE_API_URL` → mesma origem. Em desenvolvimento, `config.json` aponta para `http://127.0.0.1:8000`.
4. **Token** no `localStorage`, enviado como `Authorization: Bearer` (D29); 401 volta ao `TokenGate`. O cliente trata os dois formatos de `detail` (texto e lista do 422).
5. **UF** no formulário é escolha simples (D77). O seletor de várias UFs fica de fora.
6. **Cor de distância** portada do Busca-rodas (Haversine e escala contínua verde → vermelho), com o limite como parâmetro: **100 km** para imóveis.
7. **`municipios.json`** portado do Busca-rodas (`080bdb1`), com origem registrada como "IBGE, não verificada"; conferir origem e licença antes de publicar o repositório.
8. **Tipos** gerados pelo `openapi-typescript` a partir do `openapi.json` da D114 item 4; `types.gen.ts` versionado.
9. **Filtros da lista** (UF, distância, preço) no front, lendo todas as páginas (D112 item 6).
10. **Ícones:** SVG provisório e PNGs gerados a partir dele (`@vite-pwa/assets-generator`); a arte definitiva pode trocar depois.
11. **Frequências na tela:** 1 h, 3 h, 6 h, 12 h e diária. O horário da diária aparece na hora local e é gravado em UTC (D108 item 1).
12. **Listas de UF e regiões** portadas: um teste compara a lista de UFs com a do schema da vertical.
13. **Sem roteador:** navegação pelo estado do app; a S10 decide se precisa de rotas para o deep-link.
14. **Pacotes npm:** `vite-plugin-pwa`, `workbox-precaching`, `openapi-typescript`, `@mantine/form` (mesma versão do Mantine) e `@vite-pwa/assets-generator`.

## Consequências

- Substitui, para a S9, a parte de push da issue 33 e o `uf_multi` da issue 30.
- Complementa D2, D9, D11, D29, D30, D77, D112, D113 e D114.

> **Nota (2026-12-13, D123):** a lista de ofertas ganhou filtros de cidade e de tipo de imóvel.
