import { useMemo } from 'react';
import { MultiSelect, Select } from '@mantine/core';

import type { LinhaMunicipio } from '../../geo/useMunicipios';

// Seletores pesquisáveis de município do widget `municipio` (D116 item 2), filtrados pela UF de
// `uf_campo`. Em propriedade `array`, escolha múltipla (D119 item 3); nas demais, simples.
// O simples foi portado do Busca-rodas (`SeletorMinhaCidade.jsx`, 080bdb1). O valor é o nome do
// município como está na tabela: a UF já vem do campo `uf_campo`.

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

interface PropsMultiplo extends Comuns {
  valor: readonly string[];
  onChange: (nomes: string[]) => void;
}

export function SeletorMunicipios({ valor, onChange, ...comuns }: PropsMultiplo) {
  const { dados, placeholder, desabilitado } = useOpcoes(comuns.municipios, comuns.uf);
  return (
    <MultiSelect
      label={comuns.rotulo}
      description={comuns.descricao}
      error={comuns.erro}
      withAsterisk={comuns.obrigatorio}
      placeholder={valor.length > 0 ? undefined : placeholder}
      data={dados}
      value={[...valor]}
      onChange={onChange}
      searchable
      // D117: Enter escolhe a primeira cidade filtrada.
      selectFirstOptionOnChange
      clearSearchOnChange
      hidePickedOptions
      clearable
      limit={40}
      nothingFoundMessage="Nenhuma cidade"
      disabled={desabilitado}
    />
  );
}
