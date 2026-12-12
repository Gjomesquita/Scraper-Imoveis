// URL da API e token no `localStorage` (D29, D115 itens 3 e 4). Uso pessoal: o risco de XSS
// em `localStorage` foi aceito na D29 (cookie HttpOnly descartado).

export const CHAVE_URL = 'scraper-searcher.apiUrl';
export const CHAVE_TOKEN = 'scraper-searcher.token';

/** O mínimo do `Storage` que usamos; nos testes, um objeto em memória. */
export type Armazenamento = Pick<Storage, 'getItem' | 'setItem' | 'removeItem'>;

function ler(armazenamento: Armazenamento, chave: string): string | null {
  const valor = armazenamento.getItem(chave);
  return valor && valor.trim() ? valor.trim() : null;
}

export const lerUrlSalva = (a: Armazenamento = localStorage) => ler(a, CHAVE_URL);
export const lerToken = (a: Armazenamento = localStorage) => ler(a, CHAVE_TOKEN);

/** `null` ou vazio apaga: volta a valer a próxima fonte da ordem (D115 item 3). */
export function salvarUrl(url: string | null, a: Armazenamento = localStorage): void {
  if (url && url.trim()) a.setItem(CHAVE_URL, url.trim());
  else a.removeItem(CHAVE_URL);
}

export function salvarToken(token: string | null, a: Armazenamento = localStorage): void {
  if (token && token.trim()) a.setItem(CHAVE_TOKEN, token.trim());
  else a.removeItem(CHAVE_TOKEN);
}
