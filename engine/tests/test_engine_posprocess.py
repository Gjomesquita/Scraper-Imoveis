"""Pós-processadores: campo calculado, descarte com motivo, erro inesperado, ordem e params."""

import json
from datetime import UTC, datetime
from typing import Any

import pytest
from scraper_engine import ContextoPos, Descartar, FakeFetcher, Pipeline, PosProcessador
from scraper_engine.spec import SourceSpec, parse_spec

AGORA_ISO = "2026-12-06T12:00:00Z"


def relogio() -> datetime:
    return datetime(2026, 12, 6, 12, 0, 0, tzinfo=UTC)


def _html(payload: Any) -> str:
    return f"<script>self.__next_f.push([1,{json.dumps(json.dumps(payload))}])</script>"


def _spec(com_atributos: bool = True) -> SourceSpec:
    data: dict[str, Any] = {
        "source": "s",
        "vertical": "v",
        "extract": {"type": "rsc_json", "items_key": "i", "require": ["id"]},
        "fields": {"id": {"path": "id", "parse": ["str"]}, "n": {"path": "n"}},
    }
    if com_atributos:
        data["attributes"] = {
            "from": "props",
            "name_key": "k",
            "value_key": "v",
            "map": {"cor": {"field": "cor"}},
        }
    return parse_spec(data)


BRUTOS = [
    {"id": 1, "n": 10, "props": [{"k": "cor", "v": "azul"}]},
    {"id": 2, "n": 3, "props": []},
    {"id": 3, "n": 7, "props": []},
]


async def _roda(
    *pos: PosProcessador, params: dict[str, Any] | None = None, com_atributos: bool = True
) -> Any:
    fake = FakeFetcher({"u": _html({"i": BRUTOS})})
    p = Pipeline(_spec(com_atributos), fake, relogio, posprocessadores=pos, params=params)
    return await p.run("u")


def dobro(item: dict[str, Any], ctx: ContextoPos) -> dict[str, Any]:
    item["dobro"] = item["n"] * 2
    return item


async def test_assinatura_antiga_continua_funcionando() -> None:
    res = await _roda()
    assert res.itens[0] == {
        "fonte": "s",
        "vertical": "v",
        "id": "1",
        "n": 10,
        "atributos": {"cor": "azul"},
        "coletado_em": AGORA_ISO,
    }


async def test_campo_calculado_entra_antes_de_atributos_e_coletado_em() -> None:
    res = await _roda(dobro)
    assert [i["dobro"] for i in res.itens] == [20, 6, 14]
    assert list(res.itens[0]) == [
        "fonte",
        "vertical",
        "id",
        "n",
        "dobro",
        "atributos",
        "coletado_em",
    ]


async def test_ordem_de_chaves_estavel_mesmo_se_o_pos_reconstroi_o_dict() -> None:
    def embaralha(item: dict[str, Any], ctx: ContextoPos) -> dict[str, Any]:
        novo: dict[str, Any] = {"z_novo": 1, "a_novo": 2}
        novo.update(reversed(list(item.items())))
        return novo

    def mais_um(item: dict[str, Any], ctx: ContextoPos) -> dict[str, Any]:
        item["m_novo"] = 3
        return item

    res = await _roda(embaralha, mais_um)
    assert list(res.itens[0]) == [
        "fonte",
        "vertical",
        "id",
        "n",
        "z_novo",
        "a_novo",
        "m_novo",
        "atributos",
        "coletado_em",
    ]
    sem_attr = await _roda(embaralha, com_atributos=False)
    assert list(sem_attr.itens[0])[-1] == "coletado_em"
    assert "atributos" not in sem_attr.itens[0]


async def test_pos_nao_ve_nem_altera_coletado_em() -> None:
    vistos: list[bool] = []

    def espia(item: dict[str, Any], ctx: ContextoPos) -> dict[str, Any]:
        vistos.append("coletado_em" in item)
        item["coletado_em"] = "outro"
        return item

    res = await _roda(espia)
    assert vistos == [False, False, False]
    assert all(i["coletado_em"] == AGORA_ISO for i in res.itens)


async def test_descartar_com_motivo() -> None:
    def so_grandes(item: dict[str, Any], ctx: ContextoPos) -> dict[str, Any]:
        if item["n"] < 5:
            raise Descartar("pequeno")
        return item

    res = await _roda(so_grandes, dobro)
    assert [i["id"] for i in res.itens] == ["1", "3"]
    assert res.descartados_por_motivo == {"pos:pequeno": 1}
    assert res.paginas[0].itens == 2
    assert res.ok


def test_descartar_guarda_motivo() -> None:
    d = Descartar("fora_da_regiao")
    assert d.motivo == "fora_da_regiao"
    assert str(d) == "fora_da_regiao"


async def test_erro_inesperado_descarta_conta_e_nao_derruba_a_run() -> None:
    def quebra_no_dois(item: dict[str, Any], ctx: ContextoPos) -> dict[str, Any]:
        if item["id"] == "2":
            raise KeyError("faltou")
        return item

    chamados: list[str] = []

    def depois(item: dict[str, Any], ctx: ContextoPos) -> dict[str, Any]:
        chamados.append(item["id"])
        return item

    res = await _roda(quebra_no_dois, depois)
    assert [i["id"] for i in res.itens] == ["1", "3"]
    assert chamados == ["1", "3"]  # o item com erro não segue para o próximo
    assert res.descartados_por_motivo == {"pos_erro:KeyError": 1}
    assert len(res.erros) == 1
    assert res.erros[0].startswith("u: pós-processador ")
    assert "quebra_no_dois" in res.erros[0]
    assert "KeyError" in res.erros[0]
    assert not res.ok


async def test_retorno_que_nao_e_dict_conta_como_type_error() -> None:
    def esquece_return(item: dict[str, Any], ctx: ContextoPos) -> dict[str, Any]:
        item["x"] = 1
        return None  # type: ignore[return-value]

    res = await _roda(esquece_return)
    assert res.itens == []
    assert res.descartados_por_motivo == {"pos_erro:TypeError": 3}
    assert len(res.erros) == 3


async def test_params_e_origem_chegam_no_contexto() -> None:
    contextos: list[ContextoPos] = []

    def guarda(item: dict[str, Any], ctx: ContextoPos) -> dict[str, Any]:
        contextos.append(ctx)
        item["limite"] = ctx.params["limite"]
        return item

    params = {"limite": 5}
    res = await _roda(guarda, params=params)
    assert [i["limite"] for i in res.itens] == [5, 5, 5]
    ctx = contextos[0]
    assert (ctx.fonte, ctx.vertical) == ("s", "v")
    assert dict(ctx.params) == {"limite": 5}
    params["limite"] = 99  # o Pipeline guardou uma cópia
    assert ctx.params["limite"] == 5
    with pytest.raises(TypeError):
        ctx.params["limite"] = 1  # type: ignore[index]


async def test_sem_params_o_contexto_tem_mapeamento_vazio() -> None:
    contextos: list[ContextoPos] = []

    def guarda(item: dict[str, Any], ctx: ContextoPos) -> dict[str, Any]:
        contextos.append(ctx)
        return item

    await _roda(guarda)
    assert dict(contextos[0].params) == {}
