/**
 * O input de um campo pelo texto exato do rótulo (sem o " *" dos obrigatórios), seguindo o
 * `htmlFor` do `<label>`. O Select do Mantine rotula também a lista de opções com o mesmo
 * label, então `getByLabelText` acha dois elementos.
 */
export function entrada(rotulo: string): HTMLInputElement {
  const achados = Array.from(document.querySelectorAll('label'))
    .filter((l) => (l.textContent ?? '').replace(/\s*\*\s*$/, '').trim() === rotulo)
    .map((l) => (l.htmlFor ? document.getElementById(l.htmlFor) : null))
    .filter((e): e is HTMLInputElement => e instanceof HTMLInputElement);
  if (achados.length !== 1 || !achados[0]) {
    throw new Error(`esperava um input com o rótulo "${rotulo}", achei ${achados.length}`);
  }
  return achados[0];
}
