"""Testes da spec: validação, extensões x-*, tipos e mensagens de erro."""

from datetime import date
from pathlib import Path
from typing import Any

import pytest
from scraper_engine.errors import SpecError
from scraper_engine.spec import load_spec, parse_spec

TOY = Path(__file__).parent / "fixtures" / "toy" / "livros.yaml"


def _base() -> dict[str, Any]:
    return {
        "source": "s",
        "vertical": "v",
        "extract": {"type": "rsc_json", "items_key": "items"},
        "fields": {"id": {"path": "id"}},
    }


def test_carrega_spec_de_brinquedo() -> None:
    spec = load_spec(TOY)
    assert spec.source == "livraria-exemplo"
    assert spec.robots_policy == "strict"
    assert spec.last_verified == date(2026, 12, 5)
    assert isinstance(spec.last_verified, date)
    assert spec.extract.total_key == "totalBooks"
    assert spec.attributes is not None
    assert spec.attributes.from_ == "details"
    assert list(spec.fields) == [
        "id",
        "titulo",
        "preco",
        "paginas",
        "autor",
        "capa",
        "publicado_em",
    ]


def test_padroes() -> None:
    spec = parse_spec(_base())
    assert spec.robots_policy == "strict"
    assert spec.fields["id"].parse == []
    assert spec.extract.require == []
    assert spec.attributes is None


def test_rejeita_campo_desconhecido() -> None:
    dados = _base() | {"inesperado": 1}
    with pytest.raises(SpecError, match="inesperado"):
        parse_spec(dados)


def test_rejeita_campo_desconhecido_aninhado() -> None:
    dados = _base()
    dados["fields"]["id"]["tipo"] = "x"
    with pytest.raises(SpecError, match="fields.id.tipo"):
        parse_spec(dados)


def test_aceita_e_ignora_extensoes_x() -> None:
    dados = _base() | {"x-platform": {"a": 1}}
    dados["fields"]["id"]["x-dica"] = "ok"
    spec = parse_spec(dados)
    assert not hasattr(spec, "x-platform")
    assert "x-dica" not in spec.fields["id"].model_dump()


@pytest.mark.parametrize("campo, valor", [("robots_policy", "talvez"), ("last_verified", "ontem")])
def test_valores_invalidos(campo: str, valor: str) -> None:
    with pytest.raises(SpecError, match=campo):
        parse_spec(_base() | {campo: valor})


def test_tipo_de_extracao_invalido() -> None:
    dados = _base()
    dados["extract"]["type"] = "css"
    with pytest.raises(SpecError, match="extract.type"):
        parse_spec(dados)


def test_raiz_nao_mapeamento(tmp_path: Path) -> None:
    arq = tmp_path / "s.yaml"
    arq.write_text("- a\n- b\n", encoding="utf-8")
    with pytest.raises(SpecError, match="mapeamento"):
        load_spec(arq)


def test_yaml_malformado_e_arquivo_ausente(tmp_path: Path) -> None:
    ruim = tmp_path / "ruim.yaml"
    ruim.write_text("a: [1, 2\n", encoding="utf-8")
    with pytest.raises(SpecError, match="YAML malformado"):
        load_spec(ruim)
    with pytest.raises(SpecError, match="não foi possível ler"):
        load_spec(tmp_path / "nao-existe.yaml")


# ---------------------------------------------------------------- fetch e expect (D65)


def test_padroes_de_fetch_e_expect_vem_do_s2_e_da_d35() -> None:
    spec = parse_spec(_base())
    f = spec.fetch
    assert (f.impersonate, f.timeout_s) == ("chrome110", 30.0)
    r = f.rate_limit
    assert (r.min_delay_s, r.jitter_s, r.max_delay_s) == (7.0, 4.0, 120.0)
    assert (r.on_throttle, r.on_slow, r.slow_after_s, r.max_multiplier) == (2.0, 1.5, 8.0, 8.0)
    assert (r.decay, r.decay_after) == (0.8, 2)
    assert (r.max_requests_per_run, r.max_requests_per_hour, r.max_run_s) == (12, 90, 300.0)
    assert f.retry.retries.model_dump() == {
        "network": 2,
        "rate_limited": 2,
        "server_error": 2,
        "payload_missing": 1,
    }
    assert (f.retry.backoff_base_s, f.retry.backoff_cap_s, f.retry.max_wait_in_run_s) == (
        5.0,
        60.0,
        120.0,
    )
    assert f.breaker.thresholds.model_dump() == {
        "blocked": 2,
        "rate_limited": 3,
        "network": 5,
        "server_error": 4,
        "layout_broken": 2,
        "unexpected_redirect": 2,
        "payload_missing": 3,
    }
    assert (f.breaker.open_base_s, f.breaker.open_cap_s, f.breaker.probe_requests) == (
        1800.0,
        21600.0,
        1,
    )
    # D65: nada de fonte no engine
    assert f.guards.model_dump() == {
        "block_markers": [],
        "allowed_hosts": [],
        "allowed_path_prefixes": [],
        "min_bytes": 0,
    }
    e = spec.expect
    assert (e.min_items, e.min_valid_ratio, e.on_empty) == (None, 0.5, "error_unless_total_zero")


def test_spec_so_sobrescreve_o_que_escreve() -> None:
    dados = _base() | {
        "fetch": {
            "rate_limit": {"min_delay_s": 10},
            "retry": {"retries": {"network": 0}},
            "breaker": {"thresholds": {"blocked": 1}},
            "guards": {"block_markers": ["bloqueado"], "min_bytes": 100},
        },
        "expect": {"min_items": 20},
    }
    spec = parse_spec(dados)
    assert (spec.fetch.rate_limit.min_delay_s, spec.fetch.rate_limit.jitter_s) == (10.0, 4.0)
    assert (spec.fetch.retry.retries.network, spec.fetch.retry.retries.server_error) == (0, 2)
    assert (spec.fetch.breaker.thresholds.blocked, spec.fetch.breaker.thresholds.network) == (1, 5)
    assert spec.fetch.guards.block_markers == ["bloqueado"]
    assert (spec.expect.min_items, spec.expect.min_valid_ratio) == (20, 0.5)


@pytest.mark.parametrize(
    ("bloco", "trecho"),
    [
        ({"fetch": {"retry": {"retries": {"blocked": 1}}}}, "blocked"),  # 403 nunca é retentado
        ({"fetch": {"retry": {"retries": {"layout_broken": 1}}}}, "layout_broken"),
        ({"fetch": {"rate_limit": {"min_delay_s": 0.5}}}, "min_delay_s"),
        ({"fetch": {"rate_limit": {"min_delay_s": 30, "max_delay_s": 20}}}, "max_delay_s"),
        ({"fetch": {"rate_limit": {"decay": 1.2}}}, "decay"),
        ({"fetch": {"rate_limit": {"on_throttle": 1}}}, "on_throttle"),
        ({"fetch": {"breaker": {"thresholds": {"blocked": 0}}}}, "blocked"),
        ({"fetch": {"breaker": {"probe_requests": 2}}}, "probe_requests"),
        ({"fetch": {"breaker": {"open_base_s": 100, "open_cap_s": 50}}}, "open_cap_s"),
        ({"fetch": {"impersonate": "navegador_inventado"}}, "impersonate"),
        ({"fetch": {"timeout_s": 0}}, "timeout_s"),
        ({"fetch": {"pagination": {}}}, "pagination"),  # S5b
        ({"expect": {"min_valid_ratio": 1.5}}, "min_valid_ratio"),
        ({"expect": {"on_empty": "ok"}}, "on_empty"),
        ({"expect": {"total_path": "total"}}, "total_path"),  # D65: total só em extract
    ],
)
def test_fetch_e_expect_invalidos(bloco: dict[str, Any], trecho: str) -> None:
    with pytest.raises(SpecError, match=trecho):
        parse_spec(_base() | bloco)


def test_impersonate_conhecido_pelo_curl_cffi() -> None:
    spec = parse_spec(_base() | {"fetch": {"impersonate": "chrome120"}})
    assert spec.fetch.impersonate == "chrome120"
