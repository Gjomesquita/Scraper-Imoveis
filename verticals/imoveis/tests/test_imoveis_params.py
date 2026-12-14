"""Modelo de parâmetros de busca da vertical de imóveis (D77, D78, D79, D121).

Valida pelo mesmo caminho do CLI: ``valida_params`` do engine com o modelo registrado.
"""

from __future__ import annotations

import json
from typing import Any

import pytest
import scraper_imoveis
from scraper_engine import ParamsError, valida_params
from scraper_imoveis import ParamsImoveis
from scraper_imoveis.params import nome_oficial, params_da_busca, trecho_da_cidade


def valida(**params: Any) -> dict[str, Any]:
    return valida_params(ParamsImoveis, params)


#: Uma cidade, o mínimo de ``cidades`` (D120 item 1).
SANTOS = [{"uf": "SP", "nome": "Santos"}]


def test_vertical_registra_o_modelo_e_o_hook_da_busca() -> None:
    assert scraper_imoveis.VERTICAL.modelo_params is ParamsImoveis
    assert scraper_imoveis.VERTICAL.params_da_busca is params_da_busca


def test_minimo_e_finalidade_e_cidades() -> None:
    assert valida(finalidade="venda", cidades=SANTOS) == {
        "finalidade": "venda",
        "tipos": [],
        "cidades": [{"uf": "SP", "nome": "Santos"}],
        "bairros": [],
    }


def test_completo_sai_como_json_sem_nulos() -> None:
    validado = valida(
        finalidade="aluguel",
        tipos=["apartamento", "casa"],
        cidades=[{"uf": " rj ", "nome": " Niterói "}, {"uf": "sp", "nome": "Ubatuba"}],
        bairros=["Icaraí", "Centro"],
        preco_min_cent=150000,
        preco_max_cent=400000,
        quartos_min=2,
        area_min_m2=45,
        vagas_min=1,
    )
    assert validado == {
        "finalidade": "aluguel",
        "tipos": ["apartamento", "casa"],
        "cidades": [{"uf": "RJ", "nome": "Niterói"}, {"uf": "SP", "nome": "Ubatuba"}],
        "bairros": ["Icaraí", "Centro"],
        "preco_min_cent": 150000,
        "preco_max_cent": 400000,
        "quartos_min": 2,
        "area_min_m2": 45.0,
        "vagas_min": 1,
    }


def test_nulos_valem_como_ausentes() -> None:
    assert valida(
        finalidade="venda", cidades=SANTOS, quartos_min=None, preco_max_cent=None
    ) == valida(finalidade="venda", cidades=SANTOS)


@pytest.mark.parametrize(
    ("params", "trecho"),
    [
        ({"cidades": SANTOS}, "finalidade"),
        ({"finalidade": "venda"}, "cidades"),
        ({"finalidade": "venda", "cidades": []}, "cidades"),
        ({"finalidade": "compra", "cidades": SANTOS}, "finalidade"),
        ({"finalidade": "venda", "uf": "SP", "cidades": SANTOS}, "- uf: Extra"),  # D120 item 1
        ({"finalidade": "venda", "cidades": [{"uf": "S", "nome": "X"}]}, "duas letras"),
        ({"finalidade": "venda", "cidades": [{"uf": "SPX", "nome": "X"}]}, "duas letras"),
        ({"finalidade": "venda", "cidades": [{"uf": "S1", "nome": "X"}]}, "duas letras"),
        ({"finalidade": "venda", "cidades": [{"uf": "XX", "nome": "X"}]}, "27 UFs"),
        ({"finalidade": "venda", "cidades": [{"uf": 35, "nome": "X"}]}, "uf"),
        ({"finalidade": "venda", "cidades": [{"nome": "Santos"}]}, "uf"),
        ({"finalidade": "venda", "cidades": [{"uf": "SP"}]}, "nome"),
        ({"finalidade": "venda", "cidades": [{"uf": "SP", "nome": "  "}]}, "nome"),
        ({"finalidade": "venda", "cidades": [{"uf": "SP", "nome": 35}]}, "nome"),
        ({"finalidade": "venda", "cidades": [{"uf": "SP", "nome": "X", "ibge": 1}]}, "ibge"),
        ({"finalidade": "venda", "cidades": ["Santos"]}, "cidades"),
        ({"finalidade": "venda", "cidades": "Santos"}, "cidades"),
        ({"finalidade": "venda", "cidades": SANTOS, "cidade": "Santos"}, "cidade"),
        ({"finalidade": "venda", "cidades": SANTOS, "tipos": ["loja"]}, "tipos"),
        ({"finalidade": "venda", "cidades": SANTOS, "tipos": "apartamento"}, "tipos"),
        ({"finalidade": "venda", "cidades": SANTOS, "bairros": [""]}, "bairros"),
        ({"finalidade": "venda", "cidades": SANTOS, "desconhecido": 1}, "desconhecido"),
        ({"finalidade": "venda", "cidades": SANTOS, "preco_min_cent": -1}, "preco_min_cent"),
        ({"finalidade": "venda", "cidades": SANTOS, "quartos_min": -1}, "quartos_min"),
        ({"finalidade": "venda", "cidades": SANTOS, "vagas_min": 1.5}, "vagas_min"),
        ({"finalidade": "venda", "cidades": SANTOS, "area_min_m2": -0.5}, "area_min_m2"),
    ],
)
def test_parametros_invalidos(params: dict[str, Any], trecho: str) -> None:
    with pytest.raises(ParamsError, match=trecho):
        valida_params(ParamsImoveis, params)


@pytest.mark.parametrize("tipos", [["comercial"], ["apartamento", "comercial"]])
def test_comercial_e_recusado_com_mensagem_clara(tipos: list[str]) -> None:
    """D79, D92: comércio fica de fora até decisão nova; erro de uso, não busca vazia."""
    with pytest.raises(ParamsError, match=r"comercial ainda não é aceito na busca.*D92"):
        valida(finalidade="aluguel", cidades=SANTOS, tipos=tipos)


@pytest.mark.parametrize("tipos", [["terreno"], ["casa", "terreno"]])
def test_terreno_e_aceito_com_venda(tipos: list[str]) -> None:
    """D92: terreno volta a ser aceito na busca, sempre como venda."""
    assert valida(finalidade="venda", cidades=SANTOS, tipos=tipos)["tipos"] == tipos


def test_terreno_com_aluguel_e_recusado() -> None:
    """D92: o modelo recusa ``terreno`` com ``finalidade: aluguel``."""
    with pytest.raises(ParamsError, match=r"terreno só existe com finalidade venda \(D92\)"):
        valida(finalidade="aluguel", cidades=SANTOS, tipos=["apartamento", "terreno"])


@pytest.mark.parametrize(
    "valor", ["150000", 1500.0, 1500.5, True], ids=["texto", "float", "fracao", "bool"]
)
def test_centavos_sao_inteiros_estritos(valor: Any) -> None:
    """D36: dinheiro em centavos inteiros; texto, float e booleano não são convertidos."""
    with pytest.raises(ParamsError, match="preco_max_cent"):
        valida(finalidade="aluguel", cidades=SANTOS, preco_max_cent=valor)


def test_faixa_de_preco_invertida_e_recusada() -> None:
    with pytest.raises(ParamsError, match="maior que preco_max_cent"):
        valida(finalidade="aluguel", cidades=SANTOS, preco_min_cent=400001, preco_max_cent=400000)
    assert (
        valida(finalidade="aluguel", cidades=SANTOS, preco_min_cent=1, preco_max_cent=1)[
            "preco_min_cent"
        ]
        == 1
    )


def test_contagens_aceitam_zero_e_area_aceita_fracao() -> None:
    validado = valida(
        finalidade="venda", cidades=SANTOS, quartos_min=0, vagas_min=0, area_min_m2=30.5
    )
    assert (validado["quartos_min"], validado["vagas_min"], validado["area_min_m2"]) == (0, 0, 30.5)


def test_cidades_de_varias_ufs_e_o_mesmo_nome_em_ufs_diferentes() -> None:
    """D120 item 1: cidades de qualquer UF; o par repetido é a mesma UF e o mesmo nome."""
    cidades = [
        {"uf": "SP", "nome": "Santos"},
        {"uf": "RJ", "nome": "Paraty"},
        {"uf": "RS", "nome": "Bom Jesus"},
        {"uf": "PI", "nome": "Bom Jesus"},
    ]
    assert valida(finalidade="venda", cidades=cidades)["cidades"] == cidades


@pytest.mark.parametrize(
    "repetida",
    [
        {"uf": "SP", "nome": "Santos"},
        {"uf": "sp", "nome": " SANTOS "},
        {"uf": "SP", "nome": "Sãntos"},
    ],
)
def test_par_repetido_e_recusado(repetida: dict[str, str]) -> None:
    """D120 item 1: mesma UF e mesmo nome normalizado (sem acento, sem caixa)."""
    with pytest.raises(ParamsError, match="cidade repetida"):
        valida(finalidade="venda", cidades=[*SANTOS, {"uf": "RJ", "nome": "Paraty"}, repetida])


def test_params_da_busca_monta_um_local_por_cidade() -> None:
    """D121 itens 1 e 2: ``locais`` = um ``{uf, cidade}`` por cidade, na ordem dada, com o
    trecho da URL; nenhuma UF é juntada (sem produto entre UFs e cidades)."""
    validados = valida(
        finalidade="venda",
        cidades=[
            {"uf": "RJ", "nome": "Paraty"},
            {"uf": "SP", "nome": "Ubatuba"},
            {"uf": "RJ", "nome": "Angra dos Reis"},
        ],
    )
    copia = json.loads(json.dumps(validados))
    assert params_da_busca(validados) == {
        **validados,
        "locais": [
            {"uf": "RJ", "cidade": "paraty"},
            {"uf": "SP", "cidade": "ubatuba"},
            {"uf": "RJ", "cidade": "angra-dos-reis"},
        ],
    }
    assert validados == copia  # não muda os validados


@pytest.mark.parametrize(
    ("nome", "trecho"),
    [
        # acentos
        ("São Bento do Sapucaí", "sao-bento-do-sapucai"),
        ("Santo Antônio do Pinhal", "santo-antonio-do-pinhal"),
        ("Paraisópolis", "paraisopolis"),
        ("Itaú de Minas", "itau-de-minas"),
        ("Mogi Guaçu", "mogi-guacu"),
        # hífen
        ("Sapucaí-Mirim", "sapucai-mirim"),
        ("Xique-Xique", "xique-xique"),
        # apóstrofo vira hífen
        ("Olho d'Água das Flores", "olho-d-agua-das-flores"),
        ("Pingo-d'Água", "pingo-d-agua"),
        ("Conquista D'Oeste", "conquista-d-oeste"),
        # espaços repetidos e nas pontas, sem hífens repetidos nem nas pontas
        ("  Santo   Antônio  do Pinhal ", "santo-antonio-do-pinhal"),
        ("- Embu - Guaçu -", "embu-guacu"),
        ("São Paulo", "sao-paulo"),
    ],
)
def test_trecho_da_cidade_na_url(nome: str, trecho: str) -> None:
    """D121 item 1: sem acento, minúsculas, o que não for letra ou dígito vira hífen, sem
    hífens repetidos nem nas pontas."""
    assert trecho_da_cidade(nome) == trecho


# ---------------------------------------------------------------- tabela do IBGE (D121 item 5)


@pytest.mark.parametrize(
    ("digitado", "oficial"),
    [
        (
            {"uf": "sp", "nome": "sao bento do sapucai"},
            {"uf": "SP", "nome": "São Bento do Sapucaí"},
        ),
        ({"uf": "MG", "nome": " PARAISÓPOLIS "}, {"uf": "MG", "nome": "Paraisópolis"}),
        ({"uf": "MG", "nome": "sapucaí-mirim"}, {"uf": "MG", "nome": "Sapucaí-Mirim"}),
        (
            {"uf": "AL", "nome": "olho d'agua das flores"},
            {"uf": "AL", "nome": "Olho d'Água das Flores"},
        ),
        (
            {"uf": "SP", "nome": "Santo  Antonio do   Pinhal"},
            {"uf": "SP", "nome": "Santo Antônio do Pinhal"},
        ),
    ],
)
def test_cidade_e_gravada_com_o_nome_oficial(
    digitado: dict[str, str], oficial: dict[str, str]
) -> None:
    """D121 item 5: comparação pelo nome normalizado; o nome guardado é o da tabela."""
    assert valida(finalidade="venda", cidades=[digitado])["cidades"] == [oficial]


@pytest.mark.parametrize(
    ("cidade", "trecho"),
    [
        ({"uf": "SP", "nome": "Cidade Inexistente"}, "'Cidade Inexistente' não existe em SP"),
        # existe, mas em outra UF
        ({"uf": "SP", "nome": "Paraty"}, "'Paraty' não existe em SP"),
        ({"uf": "MG", "nome": "Bom Jesus"}, "'Bom Jesus' não existe em MG"),
        # nome com outra grafia não é corrigido (só acento, caixa e espaços)
        ({"uf": "MG", "nome": "Sapucai Mirim"}, "'Sapucai Mirim' não existe em MG"),
    ],
)
def test_cidade_fora_da_tabela_e_recusada(cidade: dict[str, str], trecho: str) -> None:
    """D121 item 5: a mensagem cita a cidade e a UF."""
    with pytest.raises(ParamsError, match=trecho) as exc:
        valida(finalidade="venda", cidades=[*SANTOS, cidade])
    assert "IBGE" in str(exc.value)


def test_nome_oficial_compara_pelo_nome_normalizado() -> None:
    assert nome_oficial("SP", "SAO PAULO") == "São Paulo"
    assert nome_oficial("RJ", "São Paulo") is None
    assert nome_oficial("XX", "São Paulo") is None


def test_schema_de_cidades_e_lista_de_objetos_com_widget_de_municipio() -> None:
    """D120 itens 1 e 6: lista obrigatória de ``{uf, nome}``, sem ``uf_campo``; sem ``uf``."""
    schema = ParamsImoveis.model_json_schema()
    props = schema["properties"]
    assert "uf" not in props and "cidade" not in props
    assert set(schema["required"]) == {"finalidade", "cidades"}
    cidades = props["cidades"]
    assert cidades["type"] == "array"
    assert cidades["minItems"] == 1
    assert cidades["x-ui"] == {"widget": "municipio"}
    ref = cidades["items"]["$ref"].removeprefix("#/$defs/")
    item = schema["$defs"][ref]
    assert item["type"] == "object"
    assert list(item["properties"]) == ["uf", "nome"]
    assert set(item["required"]) == {"uf", "nome"}
    assert item["additionalProperties"] is False
    assert list(props)[0] == "finalidade"
