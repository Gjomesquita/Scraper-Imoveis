import { useMemo } from 'react';
import { Select } from '@mantine/core';

import type { LinhaMunicipio } from '../../geo/proximidade';

// Seletor pesquisável de município, portado do Busca-rodas (`SeletorMinhaCidade.jsx`, 080bdb1).
// Serve ao widget `municipio` do schema (D116 item 2, filtrado pela UF de `uf_campo`) e à cidade
// de referência do monitoramento (sem filtro, rótulo "Cidade - UF").

export interface MunicipioEscolhido {
  nome: string;
  uf: string;
}

interface Props {
  municipios: readonly LinhaMunicipio[] | null;
  valor: MunicipioEscolhido | null;
  onChange: (municipio: MunicipioEscolhido | null) => void;
  rotulo: string;
  /** Só municípios desta UF; `undefined` = todos; `null` = UF ainda não escolhida. */
  uf?: string | null;
  descricao?: string;
  erro?: string;
  obrigatorio?: boolean;
}

const chave = (nome: string, uf: string) => `${nome}|${uf}`;

export function SeletorMunicipio({
  municipios,
  valor,
  onChange,
  rotulo,
  uf,
  descricao,
  erro,
  obrigatorio,
}: Props) {
  const filtrarPorUf = uf !== undefined;
  const dados = useMemo(() => {
    if (!municipios || (filtrarPorUf && !uf)) return [];
    return municipios
      .filter(([, u]) => !filtrarPorUf || u === uf)
      .map(([nome, u]) => ({
        value: chave(nome, u),
        label: filtrarPorUf ? nome : `${nome} - ${u}`,
      }));
  }, [municipios, filtrarPorUf, uf]);

  const semUf = filtrarPorUf && !uf;
  const placeholder = !municipios
    ? 'Carregando cidades...'
    : semUf
      ? 'Escolha a UF primeiro'
      : 'Digite para buscar uma cidade';

  const escolher = (escolhida: string | null) => {
    if (!escolhida) {
      onChange(null);
      return;
    }
    const [nome = '', u = ''] = escolhida.split('|');
    onChange(nome && u ? { nome, uf: u } : null);
  };

  return (
    <Select
      label={rotulo}
      description={descricao}
      error={erro}
      withAsterisk={obrigatorio}
      placeholder={placeholder}
      data={dados}
      value={valor ? chave(valor.nome, valor.uf) : null}
      onChange={escolher}
      searchable
      // D117: Enter escolhe a primeira cidade filtrada, como no campo de UF.
      selectFirstOptionOnChange
      clearable
      limit={40}
      nothingFoundMessage="Nenhuma cidade"
      disabled={!municipios || semUf}
    />
  );
}
