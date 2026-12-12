// Regras do formulário gerado do schema real de imóveis (D116).
import { SCHEMA_IMOVEIS } from '../test/schema';
import {
  aplicarMudanca,
  camposDoSchema,
  centavosParaReais,
  opcoesDoCampo,
  opcoesValidas,
  paraParametros,
  reaisParaCentavos,
  revalidarErros,
  validar,
  valoresIniciais,
} from './campos';

const campo = (nome: string) => {
  const c = camposDoSchema(SCHEMA_IMOVEIS).find((x) => x.nome === nome);
  if (!c) throw new Error(`campo ${nome} não existe no schema`);
  return c;
};

describe('campos do schema de imóveis', () => {
  it('escolhe o campo pelas dicas x-ui e, na falta, pelo tipo', () => {
    const tipos = Object.fromEntries(camposDoSchema(SCHEMA_IMOVEIS).map((c) => [c.nome, c.tipo]));
    expect(tipos).toEqual({
      finalidade: 'escolha',
      uf: 'escolha',
      tipos: 'escolha_multipla',
      cidades: 'municipios',
      bairros: 'lista_texto',
      preco_min_cent: 'dinheiro',
      preco_max_cent: 'dinheiro',
      quartos_min: 'inteiro',
      area_min_m2: 'numero',
      vagas_min: 'inteiro',
    });
  });

  it('rótulos vêm do title; obrigatórios do required', () => {
    expect(campo('finalidade')).toMatchObject({ rotulo: 'Finalidade', obrigatorio: true });
    expect(campo('uf')).toMatchObject({ rotulo: 'UF', obrigatorio: true });
    expect(campo('preco_max_cent')).toMatchObject({ rotulo: 'Preço máximo', obrigatorio: false });
  });

  it('x-ui.opcoes prevalece sobre o enum: comercial e outro não aparecem', () => {
    const valores = opcoesValidas(campo('tipos'), { finalidade: 'venda' }).map((o) => o.valor);
    expect(valores).toEqual(['apartamento', 'casa', 'terreno']);
  });

  it('venda aparece como Compra (D77)', () => {
    const rotulos = opcoesValidas(campo('finalidade'), {}).map((o) => o.rotulo);
    expect(rotulos).toEqual(['Compra', 'Aluguel']);
  });

  it('a finalidade é o primeiro campo (D119 item 4)', () => {
    expect(camposDoSchema(SCHEMA_IMOVEIS)[0]?.nome).toBe('finalidade');
  });

  it('terreno aparece sempre, mas só vale com finalidade venda (so_com)', () => {
    expect(opcoesDoCampo(campo('tipos')).map((o) => o.valor)).toEqual([
      'apartamento',
      'casa',
      'terreno',
    ]);
    const tipos = campo('tipos');
    expect(opcoesValidas(tipos, { finalidade: 'aluguel' }).map((o) => o.valor)).toEqual([
      'apartamento',
      'casa',
    ]);
    expect(opcoesValidas(tipos, { finalidade: null }).map((o) => o.valor)).not.toContain('terreno');
  });

  it('trocar para aluguel tira o terreno já marcado', () => {
    const antes = { ...valoresIniciais(SCHEMA_IMOVEIS), finalidade: 'venda', tipos: ['casa', 'terreno'] };
    const depois = aplicarMudanca(SCHEMA_IMOVEIS, antes, 'finalidade', 'aluguel');
    expect(depois.tipos).toEqual(['casa']);
  });

  it('marcar terreno com aluguel ou sem finalidade escolhe venda (D119 item 4)', () => {
    for (const finalidade of ['aluguel', null]) {
      const antes = { ...valoresIniciais(SCHEMA_IMOVEIS), finalidade, tipos: ['casa'] };
      const depois = aplicarMudanca(SCHEMA_IMOVEIS, antes, 'tipos', ['casa', 'terreno']);
      expect(depois).toMatchObject({ finalidade: 'venda', tipos: ['casa', 'terreno'] });
    }
  });

  it('opção sem so_com ou já satisfeita não mexe em outras propriedades', () => {
    const antes = { ...valoresIniciais(SCHEMA_IMOVEIS), finalidade: 'aluguel', tipos: [] };
    expect(aplicarMudanca(SCHEMA_IMOVEIS, antes, 'tipos', ['casa']).finalidade).toBe('aluguel');
    const venda = { ...antes, finalidade: 'venda', tipos: ['terreno'] };
    const depois = aplicarMudanca(SCHEMA_IMOVEIS, venda, 'tipos', ['terreno', 'casa']);
    expect(depois).toMatchObject({ finalidade: 'venda', tipos: ['terreno', 'casa'] });
    // Desmarcar o terreno não volta a finalidade.
    expect(aplicarMudanca(SCHEMA_IMOVEIS, depois, 'tipos', ['casa']).finalidade).toBe('venda');
  });

  it('trocar a UF limpa as cidades (uf_campo, D119 item 3)', () => {
    const antes = { ...valoresIniciais(SCHEMA_IMOVEIS), uf: 'SP', cidades: ['Campinas', 'Santos'] };
    expect(valoresIniciais(SCHEMA_IMOVEIS).cidades).toEqual([]);
    expect(aplicarMudanca(SCHEMA_IMOVEIS, antes, 'uf', 'SP').cidades).toEqual(['Campinas', 'Santos']);
    expect(aplicarMudanca(SCHEMA_IMOVEIS, antes, 'uf', 'MG').cidades).toEqual([]);
  });
});

describe('reais ↔ centavos', () => {
  it('converte sem erro de ponto flutuante', () => {
    expect(reaisParaCentavos(2500)).toBe(250000);
    expect(reaisParaCentavos(9000.01)).toBe(900001);
    expect(reaisParaCentavos(0.1 + 0.2)).toBe(30);
    expect(reaisParaCentavos(19.99)).toBe(1999);
    expect(centavosParaReais(488600)).toBe(4886);
  });

  it('parâmetros salvos em centavos voltam em reais para a tela', () => {
    const v = valoresIniciais(SCHEMA_IMOVEIS, {
      finalidade: 'aluguel',
      uf: 'SP',
      preco_max_cent: 350050,
    });
    expect(v.preco_max_cent).toBe(3500.5);
    expect(v.preco_min_cent).toBe('');
  });
});

describe('objeto de parâmetros para a API', () => {
  it('aluguel: reais viram centavos e campos vazios não vão', () => {
    const valores = {
      ...valoresIniciais(SCHEMA_IMOVEIS),
      finalidade: 'aluguel',
      uf: 'SP',
      tipos: ['apartamento'],
      cidades: ['São Paulo', ' Osasco ', ''],
      bairros: [' Pinheiros ', ''],
      preco_max_cent: 4500.5,
      quartos_min: 2,
    };
    expect(paraParametros(SCHEMA_IMOVEIS, valores)).toEqual({
      finalidade: 'aluguel',
      uf: 'SP',
      tipos: ['apartamento'],
      cidades: ['São Paulo', 'Osasco'],
      bairros: ['Pinheiros'],
      preco_max_cent: 450050,
      quartos_min: 2,
    });
  });

  it('compra com terreno e área decimal', () => {
    const valores = {
      ...valoresIniciais(SCHEMA_IMOVEIS),
      finalidade: 'venda',
      uf: 'MG',
      tipos: ['terreno'],
      preco_min_cent: 150000,
      area_min_m2: 360.5,
    };
    expect(paraParametros(SCHEMA_IMOVEIS, valores)).toEqual({
      finalidade: 'venda',
      uf: 'MG',
      tipos: ['terreno'],
      preco_min_cent: 15000000,
      area_min_m2: 360.5,
    });
  });

  it('terreno com aluguel não chega à API', () => {
    const valores = { ...valoresIniciais(SCHEMA_IMOVEIS), finalidade: 'aluguel', uf: 'SP', tipos: ['terreno'] };
    expect(paraParametros(SCHEMA_IMOVEIS, valores)).toEqual({ finalidade: 'aluguel', uf: 'SP' });
  });

  it('valida só os obrigatórios', () => {
    expect(validar(SCHEMA_IMOVEIS, valoresIniciais(SCHEMA_IMOVEIS))).toEqual({
      finalidade: 'Obrigatório',
      uf: 'Obrigatório',
    });
    expect(validar(SCHEMA_IMOVEIS, { finalidade: 'venda', uf: 'SP' })).toEqual({});
  });

  it('o erro sai quando o campo passa a valer e não volta antes do próximo envio (D117)', () => {
    const vazios = valoresIniciais(SCHEMA_IMOVEIS);
    const erros = validar(SCHEMA_IMOVEIS, vazios);

    const comUf = { ...vazios, uf: 'SP' };
    const depois = revalidarErros(SCHEMA_IMOVEIS, comUf, erros);
    expect(depois).toEqual({ finalidade: 'Obrigatório' });

    // Mudança que não resolve nada devolve o mesmo objeto (sem renderizar à toa).
    expect(revalidarErros(SCHEMA_IMOVEIS, { ...comUf, quartos_min: 2 }, depois)).toBe(depois);

    // Limpar a UF de novo não traz o aviso de volta: isso é do envio (validar).
    expect(revalidarErros(SCHEMA_IMOVEIS, vazios, depois)).toEqual({ finalidade: 'Obrigatório' });
    expect(revalidarErros(SCHEMA_IMOVEIS, vazios, {})).toEqual({});
  });
});
