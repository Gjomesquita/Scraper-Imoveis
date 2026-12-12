import { useMemo, useState } from 'react';
import { Group, MultiSelect, Select } from '@mantine/core';

import { UFS } from '../../geo/localidades';
import type { LinhaMunicipio } from '../../geo/useMunicipios';
import { chaveMunicipio, rotuloMunicipio } from '../campos';
import type { Municipio } from '../tipos';

// Seletores pesquisáveis de município do widget `municipio`:
// - simples (D116 item 2): um município da UF de `uf_campo`; o valor é o nome como está na
//   tabela. Portado do Busca-rodas (`SeletorMinhaCidade.jsx`, 080bdb1);
// - múltiplo (D120 item 6): lista de objetos `{uf, nome}` de qualquer UF, com uma UF auxiliar
//   própria que só filtra a busca.

interface Comuns {
  municipios: readonly LinhaMunicipio[] | null;
  rotulo: string;
  /** Só municípios desta UF; `null` = UF ainda não escolhida (campo desabilitado). */
  uf: string | null;
  descricao?: string;
  erro?: string;
  obrigatorio?: boolean;
}

/** Nomes da UF, na ordem da tabela, e o texto de espera. */
function useOpcoes(municipios: readonly LinhaMunicipio[] | null, uf: string | null) {
  const dados = useMemo(
    () =>
      !municipios || !uf
        ? []
        : [...new Set(municipios.filter(([, u]) => u === uf).map(([nome]) => nome))],
    [municipios, uf],
  );
  const placeholder = !municipios
    ? 'Carregando cidades...'
    : !uf
      ? 'Escolha a UF primeiro'
      : 'Digite para buscar uma cidade';
  return { dados, placeholder, desabilitado: !municipios || !uf };
}

interface PropsSimples extends Comuns {
  valor: string | null;
  onChange: (nome: string | null) => void;
}

export function SeletorMunicipio({ valor, onChange, ...comuns }: PropsSimples) {
  const { dados, placeholder, desabilitado } = useOpcoes(comuns.municipios, comuns.uf);
  return (
    <Select
      label={comuns.rotulo}
      description={comuns.descricao}
      error={comuns.erro}
      withAsterisk={comuns.obrigatorio}
      placeholder={placeholder}
      data={dados}
      value={valor}
      onChange={onChange}
      searchable
      // D117: Enter escolhe a primeira cidade filtrada, como no campo de UF.
      selectFirstOptionOnChange
      clearable
      limit={40}
      nothingFoundMessage="Nenhuma cidade"
      disabled={desabilitado}
    />
  );
}

interface PropsMultiplo {
  municipios: readonly LinhaMunicipio[] | null;
  rotulo: string;
  descricao?: string;
  erro?: string;
  obrigatorio?: boolean;
  valor: readonly Municipio[];
  onChange: (municipios: Municipio[]) => void;
}

/**
 * Escolha múltipla de municípios de qualquer UF (D120 item 6). A UF ao lado é só um auxiliar:
 * filtra a busca, não vai nos parâmetros e trocá-la não apaga as cidades já escolhidas, que
 * aparecem com a UF ("Campinas/SP"). Um município escolhido sai da lista de opções, então não dá
 * para escolhê-lo duas vezes.
 */
export function SeletorMunicipios({ valor, onChange, municipios, ...comuns }: PropsMultiplo) {
  const [uf, setUf] = useState<string | null>(() => valor[0]?.uf ?? null);

  // Opções: as escolhidas (rótulo com a UF; o Mantine as esconde da lista) e as da UF auxiliar
  // que ainda não foram escolhidas (rótulo só com o nome, para a busca casar com o nome).
  const { dados, porChave } = useMemo(() => {
    const porChave = new Map<string, Municipio>();
    const dados: { value: string; label: string }[] = [];
    for (const m of valor) {
      const chave = chaveMunicipio(m);
      if (porChave.has(chave)) continue;
      porChave.set(chave, m);
      dados.push({ value: chave, label: rotuloMunicipio(m) });
    }
    if (municipios && uf) {
      for (const [nome, u] of municipios) {
        if (u !== uf) continue;
        const m = { uf: u, nome };
        const chave = chaveMunicipio(m);
        if (porChave.has(chave)) continue;
        porChave.set(chave, m);
        dados.push({ value: chave, label: nome });
      }
    }
    return { dados, porChave };
  }, [municipios, uf, valor]);

  const placeholder = !municipios
    ? 'Carregando cidades...'
    : !uf
      ? 'Escolha a UF primeiro'
      : 'Digite para buscar uma cidade';

  return (
    <Group align="flex-start" gap="xs" wrap="nowrap">
      <Select
        label="UF"
        w={96}
        data={UFS}
        value={uf}
        onChange={setUf}
        searchable
        // D117: Enter escolhe a primeira UF filtrada.
        selectFirstOptionOnChange
        allowDeselect={false}
        nothingFoundMessage="Nenhuma"
        comboboxProps={{ width: 120, position: 'bottom-start' }}
      />
      <MultiSelect
        style={{ flex: 1, minWidth: 0 }}
        label={comuns.rotulo}
        description={comuns.descricao}
        error={comuns.erro}
        withAsterisk={comuns.obrigatorio}
        placeholder={valor.length > 0 ? undefined : placeholder}
        data={dados}
        value={valor.map(chaveMunicipio)}
        onChange={(chaves) =>
          onChange(chaves.map((c) => porChave.get(c)).filter((m): m is Municipio => !!m))
        }
        searchable
        // D117: Enter escolhe a primeira cidade filtrada.
        selectFirstOptionOnChange
        clearSearchOnChange
        hidePickedOptions
        clearable
        limit={40}
        nothingFoundMessage="Nenhuma cidade"
        disabled={!municipios || (!uf && valor.length === 0)}
      />
    </Group>
  );
}
