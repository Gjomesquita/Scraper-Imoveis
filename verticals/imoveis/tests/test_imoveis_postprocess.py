"""Pós-processamento da vertical de imóveis: testes unitários puros (dicts montados à mão).

Depende do contrato novo do engine (``Descartar``, ``ContextoPos``); se ele ainda não existir,
o módulo inteiro é pulado.
"""

from __future__ import annotations

import copy
from typing import Any

import pytest
import scraper_engine

if not hasattr(scraper_engine, "Descartar"):  # engine ainda sem o ponto de pós-processamento
    pytest.skip("scraper_engine sem Descartar/ContextoPos", allow_module_level=True)

from scraper_engine import ContextoPos, Descartar
from scraper_imoveis.postprocess import (
    CAMPOS_SEM_COLUNA,
    POSPROCESSADORES,
    calcular_total_mensal,
    conferir_coerencia,
    definir_finalidade,
    filtrar_finalidade,
    filtrar_localizacao,
    filtrar_minimos,
    filtrar_preco_e_tipo,
    mover_sem_coluna,
    normalizar_nome,
    prefixo_de_finalidade,
)


def ctx(**params: Any) -> ContextoPos:
    return ContextoPos(params=params, fonte="olx-imoveis", vertical="imoveis")


def item(
    categoria: str | None = "1002",
    preco: int | None = 250000,
    condominio: int | None = 50000,
    iptu: int | None = 10000,
    cidade: str | None = "São Paulo",
    bairro: str | None = "Vila Mariana",
    uf: str | None = "SP",
    titulo: str = "Apartamento 2 quartos, R$ 9.999 total",
) -> dict[str, Any]:
    """Item como sai da spec da OLX (antes do pós-processamento)."""
    atributos: dict[str, Any] = {"tipo_imovel": "apartamento"}
    if condominio is not None:
        atributos["condominio_cent"] = condominio
    if iptu is not None:
        atributos["iptu_cent"] = iptu
    return {
        "fonte": "olx-imoveis",
        "vertical": "imoveis",
        "codigo_na_fonte": "9000000001",
        "titulo": titulo,
        "preco": preco,
        "preco_anterior_fonte_cent": None,
        "cidade": cidade,
        "bairro": bairro,
        "uf": uf,
        "renovado_ha_s": 0,
        "categoria_id": categoria,
        "atributos": atributos,
        "coletado_em": "2026-12-07T12:00:00Z",
    }


def cid(*nomes: str, uf: str = "SP") -> list[dict[str, str]]:
    """``cidades`` como sai do modelo (D120 item 1): nomes da mesma UF."""
    return [{"uf": uf, "nome": n} for n in nomes]


def aplicar_todos(i: dict[str, Any], c: ContextoPos) -> dict[str, Any]:
    for f in POSPROCESSADORES:
        i = f(i, c)
    return i


# --- definir_finalidade (D32, D19) ---


def test_aluguel_move_preco_para_preco_aluguel_cent() -> None:
    saida = definir_finalidade(item(categoria="1002"), ctx())
    assert saida["finalidade"] == "aluguel"
    assert saida["preco_aluguel_cent"] == 250000
    assert saida["preco_venda_cent"] is None
    assert "preco" not in saida
    assert saida["categoria_id"] == "1002"


def test_venda_move_preco_para_preco_venda_cent() -> None:
    saida = definir_finalidade(item(categoria="1001", preco=80000000), ctx())
    assert saida["finalidade"] == "venda"
    assert saida["preco_venda_cent"] == 80000000
    assert saida["preco_aluguel_cent"] is None


@pytest.mark.parametrize("categoria", ["9999", None, ""])
def test_categoria_desconhecida_deixa_os_dois_precos_nulos(categoria: str | None) -> None:
    saida = definir_finalidade(item(categoria=categoria), ctx())
    assert saida["finalidade"] is None
    assert saida["preco_venda_cent"] is None
    assert saida["preco_aluguel_cent"] is None
    assert "preco" not in saida
    assert saida["categoria_id"] == categoria


def test_finalidade_ocupa_a_posicao_de_preco() -> None:
    chaves = list(definir_finalidade(item(), ctx()))
    i = chaves.index("finalidade")
    assert chaves[i : i + 4] == [
        "finalidade",
        "preco_venda_cent",
        "preco_aluguel_cent",
        "preco_anterior_fonte_cent",
    ]


def test_funcoes_nao_alteram_o_item_de_entrada() -> None:
    original = item()
    copia = copy.deepcopy(original)
    aplicar_todos(original, ctx(cidades=cid("sao paulo"), bairros=["vila mariana"]))
    assert original == copia


# --- calcular_total_mensal (D19) ---


def test_total_mensal_soma_aluguel_condominio_iptu_em_centavos() -> None:
    saida = calcular_total_mensal(definir_finalidade(item(), ctx()), ctx())
    assert saida["total_mensal_cent"] == 250000 + 50000 + 10000
    assert isinstance(saida["total_mensal_cent"], int)


def test_condominio_zero_e_diferente_de_ausente() -> None:
    zero = calcular_total_mensal(definir_finalidade(item(condominio=0), ctx()), ctx())
    ausente = calcular_total_mensal(definir_finalidade(item(condominio=None), ctx()), ctx())
    assert zero["total_mensal_cent"] == ausente["total_mensal_cent"] == 260000
    assert zero["atributos"]["condominio_cent"] == 0
    assert "condominio_cent" not in ausente["atributos"]


def test_iptu_ausente_conta_zero_no_total() -> None:
    saida = calcular_total_mensal(definir_finalidade(item(iptu=None), ctx()), ctx())
    assert saida["total_mensal_cent"] == 300000
    assert "iptu_cent" not in saida["atributos"]


@pytest.mark.parametrize("categoria", ["1001", "9999"])
def test_total_mensal_nulo_fora_de_aluguel(categoria: str) -> None:
    saida = calcular_total_mensal(definir_finalidade(item(categoria=categoria), ctx()), ctx())
    assert "total_mensal_cent" in saida  # decisão: chave presente, valor nulo (postprocess.py)
    assert saida["total_mensal_cent"] is None


def test_total_mensal_vem_logo_depois_de_preco_aluguel() -> None:
    chaves = list(calcular_total_mensal(definir_finalidade(item(), ctx()), ctx()))
    assert chaves[chaves.index("preco_aluguel_cent") + 1] == "total_mensal_cent"


def test_aluguel_sem_preco_nao_tem_total() -> None:
    saida = calcular_total_mensal(definir_finalidade(item(preco=None), ctx()), ctx())
    assert saida["finalidade"] == "aluguel"
    assert saida["total_mensal_cent"] is None


# --- filtrar_finalidade ---


def test_filtro_de_finalidade_descarta_a_outra() -> None:
    venda = definir_finalidade(item(categoria="1001"), ctx())
    with pytest.raises(Descartar) as exc:
        filtrar_finalidade(venda, ctx(finalidade="aluguel"))
    assert exc.value.motivo == "finalidade_diferente"


def test_filtro_de_finalidade_descarta_finalidade_desconhecida() -> None:
    sem = definir_finalidade(item(categoria="9999"), ctx())
    with pytest.raises(Descartar):
        filtrar_finalidade(sem, ctx(finalidade="venda"))


def test_filtro_de_finalidade_mantem_a_igual_e_sem_param_nao_filtra() -> None:
    aluguel = definir_finalidade(item(), ctx())
    assert filtrar_finalidade(aluguel, ctx(finalidade="aluguel")) == aluguel
    assert filtrar_finalidade(aluguel, ctx()) == aluguel


# --- filtrar_localizacao (D20, D50) ---


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        ("São Paulo", "sao paulo"),
        ("  SÃO   PAULO ", "sao paulo"),
        ("Jardim\tAmérica", "jardim america"),
        ("Itaquaquecetuba", "itaquaquecetuba"),
    ],
)
def test_normalizar_nome(texto: str, esperado: str) -> None:
    assert normalizar_nome(texto) == esperado


def test_cidade_compara_sem_acento_e_sem_caixa() -> None:
    i = item(cidade="São Paulo")
    assert filtrar_localizacao(i, ctx(cidades=cid("sao paulo"))) == i
    assert filtrar_localizacao(i, ctx(cidades=cid("SAO  PAULO"))) == i


def test_cidades_aceita_qualquer_cidade_da_lista() -> None:
    """D119, D120 item 2: a oferta passa se o par (UF, cidade normalizada) está na lista."""
    lista = cid("Santo André", "SÃO PAULO", "  guarulhos ")
    for nome in ("Santo André", "São Paulo", "Guarulhos", "santo andre"):
        i = item(cidade=nome)
        assert filtrar_localizacao(i, ctx(cidades=lista)) == i
    with pytest.raises(Descartar) as exc:
        filtrar_localizacao(item(cidade="Campinas"), ctx(cidades=lista))
    assert exc.value.motivo == "cidade_diferente"


def test_cidade_e_uf_sao_conferidas_juntas() -> None:
    """D120 item 2: o mesmo nome em outra UF é ``cidade_diferente``; a UF do item é
    comparada sem caixa e sem espaços nas pontas."""
    lista = [{"uf": "MG", "nome": "Bom Jesus"}, {"uf": "SP", "nome": "Ubatuba"}]
    for uf in ("MG", " mg "):
        i = item(cidade="Bom Jesus", uf=uf)
        assert filtrar_localizacao(i, ctx(cidades=lista)) == i
    assert filtrar_localizacao(item(cidade="Ubatuba"), ctx(cidades=lista))
    for cidade, uf in (("Bom Jesus", "PI"), ("Ubatuba", "RJ"), ("Paraty", "SP")):
        with pytest.raises(Descartar) as exc:
            filtrar_localizacao(item(cidade=cidade, uf=uf), ctx(cidades=lista))
        assert exc.value.motivo == "cidade_diferente", (cidade, uf)


def test_cidade_diferente_e_sem_cidade_ou_sem_uf() -> None:
    with pytest.raises(Descartar) as exc:
        filtrar_localizacao(item(cidade="Santo André"), ctx(cidades=cid("São Paulo")))
    assert exc.value.motivo == "cidade_diferente"
    for vazia in (None, "", "   "):
        with pytest.raises(Descartar) as exc:
            filtrar_localizacao(item(cidade=vazia), ctx(cidades=cid("São Paulo", "Santos")))
        assert exc.value.motivo == "sem_cidade"
        # D120 item 2: oferta sem UF também é ``sem_cidade``.
        with pytest.raises(Descartar) as exc:
            filtrar_localizacao(item(uf=vazia), ctx(cidades=cid("São Paulo")))
        assert exc.value.motivo == "sem_cidade"


def test_bairros_compara_sem_acento_e_descarta_fora_da_lista() -> None:
    i = item(bairro="Jardim América")
    assert filtrar_localizacao(i, ctx(bairros=["jardim america", "Moema"])) == i
    with pytest.raises(Descartar) as exc:
        filtrar_localizacao(i, ctx(bairros=["Moema"]))
    assert exc.value.motivo == "bairro_diferente"
    with pytest.raises(Descartar) as exc:
        filtrar_localizacao(item(bairro=None), ctx(bairros=["Moema"]))
    assert exc.value.motivo == "sem_bairro"


def test_cidade_e_conferida_antes_do_bairro() -> None:
    with pytest.raises(Descartar) as exc:
        filtrar_localizacao(
            item(cidade="Campinas", bairro=None), ctx(cidades=cid("São Paulo"), bairros=["Moema"])
        )
    assert exc.value.motivo == "cidade_diferente"


def test_sem_params_nada_e_filtrado() -> None:
    sem_local = item(cidade=None, bairro=None)
    assert filtrar_localizacao(sem_local, ctx()) == sem_local
    assert filtrar_localizacao(sem_local, ctx(cidades=[], bairros=[])) == sem_local


# --- mover_sem_coluna (D39) ---


def com_atributos(**atributos: Any) -> dict[str, Any]:
    i = item()
    i["atributos"] = {**i["atributos"], **atributos}
    return i


@pytest.mark.parametrize(
    ("param", "atributo", "nome"),
    [
        ("quartos_min", "quartos", "quartos"),
        ("area_min_m2", "area_m2", "area"),
        ("vagas_min", "vagas", "vagas"),
    ],
)
def test_minimo_descarta_abaixo_e_mantem_igual_ou_acima(
    param: str, atributo: str, nome: str
) -> None:
    """D79: quartos, área e vagas mínimos são filtro depois da extração (>=)."""
    c = ctx(**{param: 2})
    with pytest.raises(Descartar) as exc:
        filtrar_minimos(com_atributos(**{atributo: 1}), c)
    assert exc.value.motivo == f"{nome}_abaixo_do_minimo"
    for valor in (2, 3):
        i = com_atributos(**{atributo: valor})
        assert filtrar_minimos(i, c) == i


@pytest.mark.parametrize(
    ("param", "nome"), [("quartos_min", "quartos"), ("area_min_m2", "area"), ("vagas_min", "vagas")]
)
def test_minimo_descarta_item_sem_o_atributo(param: str, nome: str) -> None:
    """Como o filtro de cidade (D50): sem o valor, o item não prova que atende ao mínimo."""
    with pytest.raises(Descartar) as exc:
        filtrar_minimos(item(), ctx(**{param: 0}))
    assert exc.value.motivo == f"sem_{nome}"


def test_minimo_de_area_com_fracao_e_sem_params_nada_e_filtrado() -> None:
    i = com_atributos(quartos=None, area_m2=45.5, vagas=None)
    assert filtrar_minimos(i, ctx(area_min_m2=45.5)) == i
    with pytest.raises(Descartar, match="area_abaixo_do_minimo"):
        filtrar_minimos(i, ctx(area_min_m2=45.6))
    assert filtrar_minimos(i, ctx()) == i
    assert filtrar_minimos(i, ctx(quartos_min=None)) == i


def test_minimos_sao_conferidos_em_ordem() -> None:
    i = com_atributos(quartos=1, area_m2=10.0, vagas=0)
    with pytest.raises(Descartar, match="quartos_abaixo_do_minimo"):
        filtrar_minimos(i, ctx(quartos_min=2, area_min_m2=50, vagas_min=1))


def test_campos_sem_coluna_vao_para_o_fim_de_atributos_sem_mudar_o_valor() -> None:
    entrada = item(categoria=None)
    saida = mover_sem_coluna(entrada, ctx())
    for campo in CAMPOS_SEM_COLUNA:
        assert campo not in saida
        assert saida["atributos"][campo] == entrada[campo]
    assert list(saida["atributos"])[-2:] == list(CAMPOS_SEM_COLUNA)
    assert saida["atributos"]["categoria_id"] is None  # nulo continua presente


def test_mover_sem_coluna_sem_os_campos_nao_cria_chave() -> None:
    entrada = {k: v for k, v in item().items() if k not in CAMPOS_SEM_COLUNA}
    assert mover_sem_coluna(entrada, ctx()) == entrada


# --- regras gerais ---


def test_titulo_nunca_influencia_a_saida() -> None:
    """D18/I5: trocar o título só troca o título na saída."""
    c = ctx(finalidade="aluguel", cidades=cid("São Paulo"))
    a = aplicar_todos(item(titulo="Aluguel R$ 1.000 total, venda R$ 1 milhão"), c)
    b = aplicar_todos(item(titulo="x"), c)
    assert {k: v for k, v in a.items() if k != "titulo"} == {
        k: v for k, v in b.items() if k != "titulo"
    }


def test_ordem_dos_posprocessadores() -> None:
    assert POSPROCESSADORES == (
        definir_finalidade,
        conferir_coerencia,
        filtrar_finalidade,
        filtrar_localizacao,
        filtrar_minimos,
        filtrar_preco_e_tipo,
        calcular_total_mensal,
        mover_sem_coluna,
    )


# D85: faixa de preço e tipos depois da extração.
def _ctx_pt(**params: Any) -> ContextoPos:
    return ContextoPos(params=params, fonte="olx-imoveis", vertical="imoveis")


def _item_pt(preco_aluguel: int | None, tipo: str | None) -> dict[str, Any]:
    return {
        "preco_venda_cent": None,
        "preco_aluguel_cent": preco_aluguel,
        "atributos": {"tipo_imovel": tipo},
    }


@pytest.mark.parametrize(
    ("item", "params", "motivo"),
    [
        (_item_pt(None, "casa"), {"preco_min_cent": 1}, "sem_preco"),
        (_item_pt(99, "casa"), {"preco_min_cent": 100}, "preco_abaixo_do_minimo"),
        (_item_pt(201, "casa"), {"preco_max_cent": 200}, "preco_acima_do_maximo"),
        (_item_pt(150, None), {"tipos": ["casa"]}, "sem_tipo"),
        (_item_pt(150, "apartamento"), {"tipos": ["casa"]}, "tipo_diferente"),
    ],
)
def test_filtrar_preco_e_tipo_descarta(
    item: dict[str, Any], params: dict[str, Any], motivo: str
) -> None:
    with pytest.raises(Descartar) as exc:
        filtrar_preco_e_tipo(item, _ctx_pt(**params))
    assert exc.value.motivo == motivo


def test_filtrar_preco_e_tipo_mantem_dentro_da_faixa_e_do_tipo() -> None:
    item = _item_pt(150, "casa")
    params = {"preco_min_cent": 150, "preco_max_cent": 150, "tipos": ["casa"]}
    assert filtrar_preco_e_tipo(item, _ctx_pt(**params)) == item
    assert filtrar_preco_e_tipo(item, _ctx_pt()) == item


# --- D92: terreno é venda; comércio fica sem finalidade ---


def test_terreno_e_venda() -> None:
    saida = definir_finalidade(item(categoria="1100"), ctx())
    assert (saida["finalidade"], saida["preco_venda_cent"], saida["preco_aluguel_cent"]) == (
        "venda",
        250000,
        None,
    )


def test_comercio_continua_sem_finalidade() -> None:
    saida = definir_finalidade(item(categoria="1120"), ctx())
    assert (saida["finalidade"], saida["preco_venda_cent"], saida["preco_aluguel_cent"]) == (
        None,
        None,
        None,
    )


# --- D88: invariantes de coerência (camada 2) ---


def com_tipo(categoria: str | None, tipo: str | None, bruto: str | None) -> dict[str, Any]:
    """Item como sai da spec, com o tipo e o texto do tipo dados."""
    i = item(categoria=categoria)
    i["atributos"] = {**i["atributos"], "tipo_imovel": tipo}
    if bruto is not None:
        i["atributos"]["tipo_imovel_bruto"] = bruto
    return i


def coerente(categoria: str | None, tipo: str | None, bruto: str | None) -> dict[str, Any]:
    """Item depois de ``definir_finalidade``."""
    return definir_finalidade(com_tipo(categoria, tipo, bruto), ctx())


@pytest.mark.parametrize(
    ("texto", "prefixo"),
    [
        ("Venda - apartamento padrão", "venda"),
        ("Aluguel - casa padrão", "aluguel"),
        ("  aluguel-quarto", "aluguel"),
        ("VENDA", "venda"),
        ("Terrenos", None),
        ("Vendas e locação", None),
        ("Apartamento à venda", None),
        (None, None),
    ],
)
def test_prefixo_de_finalidade(texto: str | None, prefixo: str | None) -> None:
    assert prefixo_de_finalidade(texto) == prefixo


@pytest.mark.parametrize(
    ("categoria", "tipo", "bruto", "motivo"),
    [
        # lançamento injetado numa busca de aluguel: categoria 1002, texto "Venda - ..."
        ("1002", "apartamento", "Venda - apartamento padrão", "finalidade_conflitante"),
        ("1001", "casa", "Aluguel - casa padrão", "finalidade_conflitante"),
        # lançamento injetado numa busca de terrenos: categoria 1100, tipo apartamento
        ("1100", "apartamento", "Venda - apartamento padrão", "tipo_conflitante"),
        ("1100", "outro", "Chácara", "tipo_conflitante"),
    ],
)
def test_conferir_coerencia_descarta(
    categoria: str, tipo: str | None, bruto: str | None, motivo: str
) -> None:
    with pytest.raises(Descartar) as exc:
        conferir_coerencia(coerente(categoria, tipo, bruto), ctx())
    assert exc.value.motivo == motivo


@pytest.mark.parametrize(
    ("categoria", "tipo", "bruto"),
    [
        ("1002", "apartamento", "Aluguel - apartamento padrão"),
        ("1001", "casa", "Venda - casa padrão"),
        ("1002", "apartamento", "Apartamento"),  # sem prefixo, não confere
        ("1002", None, None),  # sem tipo nenhum
        ("1100", "terreno", "Terrenos"),
        ("1100", None, None),  # sem tipo, não confere o tipo
        ("1120", "apartamento", "Venda - apartamento padrão"),  # sem finalidade, não confere
        (None, "apartamento", "Venda - apartamento padrão"),  # categoria desconhecida
    ],
)
def test_conferir_coerencia_mantem(
    categoria: str | None, tipo: str | None, bruto: str | None
) -> None:
    entrada = coerente(categoria, tipo, bruto)
    original = copy.deepcopy(entrada)
    assert conferir_coerencia(entrada, ctx()) == entrada
    assert entrada == original


def test_coerencia_vem_antes_dos_filtros_da_busca() -> None:
    """O injetado de terrenos numa busca de apartamentos sai pelo defeito, não pelo filtro."""
    c = ctx(finalidade="venda", tipos=["apartamento"], cidades=cid("Outra Cidade"))
    with pytest.raises(Descartar) as exc:
        aplicar_todos(com_tipo("1100", "apartamento", "Venda - apartamento padrão"), c)
    assert exc.value.motivo == "tipo_conflitante"
