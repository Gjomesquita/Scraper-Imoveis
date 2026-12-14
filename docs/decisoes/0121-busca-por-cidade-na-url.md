# D121: A busca na OLX é por cidade, na URL

- Data: 2026-12-13
- Estado: Decidido

## Contexto

A D120 manteve uma busca por UF enquanto a URL por cidade não fosse verificada. A verificação de 2026-12-12 (`docs/fontes/olx-imoveis.md`, 6 requisições autorizadas) mostrou:

- o formato `/imoveis/{venda|aluguel}/{casas|apartamentos}/estado-{uf}/{cidade}` (e `/imoveis/terrenos/estado-{uf}/{cidade}`) é respeitado, inclusive em cidades pequenas fora do rodapé. O trecho da cidade é o nome do município sem acento, em minúsculas e com hífen; a OLX identifica a cidade pelo código IBGE (`loc_municipality_id`);
- quando a cidade tem poucos anúncios, a OLX completa a página com cidades próximas e marca o ponto da expansão em `expansionLoc` (`index`); o `totalOfAds` passa a ser o do conjunto expandido;
- um nome que a OLX não conhece é redirecionado (308) para a categoria no Brasil inteiro.

A busca por UF lê só as 3 primeiras páginas do estado inteiro e quase nunca alcança cidade pequena (nenhum anúncio das cidades do primeiro monitoramento do autor nas ~900 ofertas das fixtures).

## Decisão

1. **Uma busca por cidade e tipo.** A URL leva a cidade: `/{finalidade}/{tipo}/estado-{uf}/{cidade}`, `/terrenos/estado-{uf}/{cidade}` para terreno e `/{finalidade}/estado-{uf}/{cidade}` sem tipo (este último [NV]). O trecho da cidade sai do nome oficial: sem acento, minúsculas, o que não for letra ou dígito vira hífen, sem hífens repetidos nem nas pontas. A busca por UF deixa de existir. O filtro por (UF, cidade) depois da extração (D120 item 2) fica como garantia.
2. **Engine: `expand` com lista de objetos.** Um elemento de `expand` que é objeto tem as chaves somadas aos parâmetros daquela busca (ex.: `{uf, cidade}` juntos, sem produto entre UFs e cidades). A vertical de imóveis monta essa lista em `params_da_busca` (D120 item 3). O engine continua sem saber de imóveis.
3. **Parar na expansão.** A spec pode declarar a chave do payload que marca a expansão da região (na OLX, `expansionLoc`). Página com a marca é a última da busca: a paginação para ali. Os itens de outras cidades dessa página saem pelo filtro do item 1.
4. **Duas páginas por busca.** `max_pages` da spec da OLX passa a 2 (até 100 anúncios por cidade e tipo). O teto de 18 requisições por execução e a recusa do que não cabe (D120 itens 4 e 5) continuam; a conta usa as 2 páginas: cabem até 9 combinações de cidade e tipo.
5. **Cidade conferida ao salvar.** O servidor recusa (422) a cidade cujo nome não existe naquela UF na tabela de municípios do IBGE, comparando pelo nome normalizado, e guarda o nome oficial da tabela. A vertical ganha uma cópia da tabela (nome e UF), mantida igual à do front por teste.
6. **Cidade que a OLX não reconhece, na execução.** A busca dessa cidade é descartada como hoje (redirecionamento, D90); o aviso registrado cita a URL da busca, que traz a cidade. A execução fica parcial e não marca sumiço (D35) até o nome ser corrigido.
7. **Formulário: cidades em lista.** As cidades escolhidas aparecem abaixo do campo, uma por linha ("Nome/UF"), cada uma com o botão de remover, no lugar das etiquetas dentro do campo.

## Consequências

- Encerra a D20 (provisória) e a D119 item 5; substitui a D120 item 3 (busca por UF) e ajusta a D120 itens 4 e 5 (2 páginas na conta), a D81 (teto de páginas da OLX) e a D50 (o filtro vira garantia).
- O primeiro monitoramento do autor (4 cidades, casa e terreno) faz 8 buscas e até 16 requisições. Monitoramentos separados por tipo (compra de casas, compra de terrenos, aluguel) cabem com folga.
- Cidade com mais de 100 anúncios do tipo, dentro da faixa de preço, não é lida inteira.
- Nome cujo trecho a OLX escreve diferente do derivado (apóstrofo, grafia divergente do IBGE) só aparece na execução (item 6); se surgir, uma tabela de exceções é decisão nova.
- `docs/plano/02` (seções 1.2 a 1.6) descreve o rodapé antigo; vale a verificação de 2026-12-12.

> **Nota (2026-12-13, implementação):** na spec, o item 2 é `search.expand_objects: {parametro: [chaves]}` (na OLX, `expand: [tipos, locais]` com `expand_objects: {locais: [uf, cidade]}`) e o item 3 é `extract.expansion_key` (na OLX, `expansionLoc`; valor nulo ou vazio não marca). A busca que para na marca termina como `completed`, sem aviso próprio. O trecho da cidade é derivado na vertical (`trecho_da_cidade`). A comparação com a tabela do IBGE usa `normalizar_nome` (acento, caixa e espaços); hífen e apóstrofo contam.
