import { useMemo, useState } from 'react';
import { CloseButton, Group, List, Select, Stack, Text } from '@mantine/core';

import { UFS } from '../../geo/localidades';
import type { LinhaMunicipio } from '../../geo/useMunicipios';
import { chaveMunicipio, rotuloMunicipio } from '../campos';
import type { Municipio } from '../tipos';

// Seletores pesquisáveis de município do widget `municipio`:
// - simples (D116 item 2): um município da UF de `uf_campo`; o valor é o nome como está na
//   tabela. Portado do Busca-rodas (`SeletorMinhaCidade.jsx`, 080bdb1);
// - múltiplo (D120 item 6): lista de objetos `{uf, nome}` de qualquer UF, com uma UF auxiliar
//   própria que só filtra a busca; as escolhidas ficam numa lista abaixo do campo (D121 item 7).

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
 * filtra a busca, não vai nos parâmetros e trocá-la não apaga as cidades já escolhidas.
 *
 * O campo de cidade só acrescenta: escolher uma opção (clique ou Enter, D117) a põe no fim da
 * lista e limpa a busca. As escolhidas aparecem abaixo do campo, uma por linha com a UF
 * ("Campinas/SP") e o botão de remover (D121 item 7), e saem das opções, então não dá para
 * escolher a mesma duas vezes.
 */
export function SeletorMunicipios({ valor, onChange, municipios, ...comuns }: PropsMultiplo) {
  const [uf, setUf] = useState<string | null>(() => valor[0]?.uf ?? null);
  const [busca, setBusca] = useState('');

  // Opções: as cidades da UF auxiliar que ainda não foram escolhidas (rótulo só com o nome, para
  // a busca casar com o nome).
  const { dados, porChave } = useMemo(() => {
    const escolhidas = new Set(valor.map(chaveMunicipio));
    const porChave = new Map<string, Municipio>();
    const dados: { value: string; label: string }[] = [];
    if (municipios && uf) {
      for (const [nome, u] of municipios) {
        if (u !== uf) continue;
        const m = { uf: u, nome };
        const chave = chaveMunicipio(m);
        if (escolhidas.has(chave) || porChave.has(chave)) continue;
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

  function acrescentar(chave: string | null) {
    const m = chave ? porChave.get(chave) : undefined;
    setBusca('');
    if (m) onChange([...valor, m]);
  }

  function remover(chave: string) {
    onChange(valor.filter((m) => chaveMunicipio(m) !== chave));
  }

  return (
    <Stack gap="xs">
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
        <Select
          style={{ flex: 1, minWidth: 0 }}
          label={comuns.rotulo}
          description={comuns.descricao}
          error={comuns.erro}
          withAsterisk={comuns.obrigatorio}
          placeholder={placeholder}
          data={dados}
          // Sempre vazio: a escolha vai para a lista abaixo.
          value={null}
          onChange={acrescentar}
          searchValue={busca}
          onSearchChange={setBusca}
          searchable
          // D117: Enter escolhe a primeira cidade filtrada.
          selectFirstOptionOnChange
          limit={40}
          nothingFoundMessage="Nenhuma cidade"
          disabled={!municipios || !uf}
        />
      </Group>
      {valor.length > 0 && (
        <List listStyleType="none" spacing={4} role="list" aria-label="Cidades escolhidas">
          {valor.map((m) => {
            const chave = chaveMunicipio(m);
            const rotulo = rotuloMunicipio(m);
            return (
              <List.Item key={chave}>
                <Group gap="xs" wrap="nowrap">
                  <Text size="sm">{rotulo}</Text>
                  <CloseButton
                    aria-label={`Remover ${rotulo}`}
                    title={`Remover ${rotulo}`}
                    onClick={() => remover(chave)}
                  />
                </Group>
              </List.Item>
            );
          })}
        </List>
      )}
    </Stack>
  );
}
