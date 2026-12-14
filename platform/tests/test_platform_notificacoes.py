"""Notificações push (S10, D124): agregação, marcação, desfecho dos envios, disjuntor, textos,
canal Web Push e chaves VAPID.

Nenhuma requisição sai da máquina: o ``Notificador`` recebe um canal falso, e o
``WebPushChannel`` recebe uma sessão HTTP falsa (o ``pywebpush`` cifra e assina de verdade, mas
o ``post`` não vai à rede).
"""

from __future__ import annotations

import base64
import os
import sqlite3
import threading
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from random import Random
from typing import Any

import pytest
from py_vapid import Vapid  # type: ignore[import-untyped]
from scraper_engine import EstadoDisjuntor, FakeFetcher, VerticalRegistrada
from scraper_platform import cli
from scraper_platform.agendador import Agendador
from scraper_platform.config import Config, ConfigError
from scraper_platform.executor import executar_monitoramento_async
from scraper_platform.notificacoes import (
    TEXTOS_PADRAO,
    Inscricao,
    Notificacao,
    Notificador,
    ResultadoEnvio,
    TextosError,
    TextosNotificacao,
    WebPushChannel,
    chave_publica_vapid,
    confere_vapid,
    formata_reais,
    gerar_par_vapid,
    textos_da_vertical,
)
from scraper_platform.notificacoes.textos import (
    EventoTexto,
    carregar_textos,
    corpo_novidades,
    textos_de_dados,
)
from scraper_platform.store import (
    SqliteHealthStore,
    atualizar_monitoramento,
    listar_assinaturas,
    salvar_assinatura,
)
from scraper_platform.tempo import iso_z

T0 = datetime(2026, 12, 7, 12, 0, 0, tzinfo=UTC)
T_AVISO = T0 + timedelta(hours=5)
URL_A = "https://a.example/livros/ficcao"
NovoLivros = Callable[..., int]
Rodar = Callable[..., Any]
FabricaItem = Callable[..., dict[str, Any]]

TEXTOS = textos_de_dados(
    {
        "titulo": "{monitoramento}",
        "novos": {"um": "1 imóvel novo", "varios": "{n} imóveis novos"},
        "quedas": {"um": "1 queda de preço", "varios": "{n} quedas de preço"},
        "juncao": " e ",
        "um_novo": "Imóvel novo: {anuncio}, {preco}",
        "uma_queda": "Preço caiu: {anuncio}, de {de} para {para}",
        "preco": {"campos": ["preco_aluguel_cent", "preco_venda_cent"], "ausente": "sem preço"},
    }
)


class CanalFalso:
    """Canal sem rede: guarda os envios e a thread de cada um; responde por endpoint."""

    def __init__(
        self,
        respostas: dict[str, ResultadoEnvio] | None = None,
        erros: dict[str, Exception] | None = None,
    ) -> None:
        self.respostas = respostas or {}
        self.erros = erros or {}
        self.envios: list[tuple[Inscricao, Notificacao]] = []
        self.threads: list[int] = []

    def enviar(self, inscricao: Inscricao, notificacao: Notificacao) -> ResultadoEnvio:
        self.threads.append(threading.get_ident())
        self.envios.append((inscricao, notificacao))
        if inscricao.endpoint in self.erros:
            raise self.erros[inscricao.endpoint]
        return self.respostas.get(inscricao.endpoint, ResultadoEnvio(ok=True, status_http=201))

    def notificacoes(self) -> list[Notificacao]:
        return [n for _, n in self.envios]


def _notificador(
    conn: sqlite3.Connection, canal: CanalFalso | None, textos: TextosNotificacao = TEXTOS
) -> Notificador:
    return Notificador(
        conn, canal, chave_publica="publica", textos=lambda _: textos, agora=lambda: T_AVISO
    )


def _inscreve(conn: sqlite3.Connection, *endpoints: str) -> None:
    for e in endpoints:
        salvar_assinatura(conn, e, "p256dh", "auth", "navegador", agora=T0)


def _evento(conn: sqlite3.Connection, mon: int, tipo: str, codigo: str) -> dict[str, Any]:
    linha = conn.execute(
        "SELECT e.* FROM evento e JOIN anuncio a ON a.id = e.anuncio_id"
        " WHERE e.monitoramento_id = ? AND e.tipo = ? AND a.codigo_na_fonte = ?",
        (mon, tipo, codigo),
    ).fetchone()
    assert linha is not None, (tipo, codigo)
    return dict(linha)


def _reaparecido(conn: sqlite3.Connection, mon: int, codigo: str) -> None:
    """Grava um ``reaparecido`` na última verificação (o caminho real exige exclusão e sumiço)."""
    vid = conn.execute("SELECT MAX(id) FROM verificacao WHERE monitoramento_id = ?", (mon,))
    anuncio = conn.execute("SELECT id FROM anuncio WHERE codigo_na_fonte = ?", (codigo,))
    conn.execute(
        "INSERT INTO evento (monitoramento_id, verificacao_id, anuncio_id, tipo, criado_em)"
        " VALUES (?, ?, ?, 'reaparecido', ?)",
        (mon, vid.fetchone()[0], anuncio.fetchone()[0], iso_z(T0)),
    )


@pytest.fixture
def eventos(rodar: Rodar, item: FabricaItem, conn: sqlite3.Connection, mon: int) -> int:
    """Linha de base com 1 e 2; depois 1 mais barato (queda), 3 e 4 novos, 5 novo renovado e
    2 reaparecido. Devolve o monitoramento."""
    rodar([item("1"), item("2")], minutos=0)
    rodar(
        [
            item("1", preco_aluguel_cent=250000, total_mensal_cent=310000),
            item("2"),
            item("3"),
            item("4", preco_aluguel_cent=None, total_mensal_cent=None),
            item("5", atributos={"renovado_ha_s": 3600}),
        ],
        minutos=60,
    )
    _reaparecido(conn, mon, "2")
    return mon


# ---------------------------------------------------------------- agregação e marcação


async def test_uma_notificacao_junta_novidades_e_quedas(
    conn: sqlite3.Connection, eventos: int
) -> None:
    canal = CanalFalso()
    _inscreve(conn, "https://push.test/a", "https://push.test/b")
    r = await _notificador(conn, canal).apos_execucao(eventos)

    assert r is not None and (r.enviadas, r.falhas) == (2, 0)
    assert [i.endpoint for i, _ in canal.envios] == ["https://push.test/a", "https://push.test/b"]
    n = canal.notificacoes()[0]
    assert canal.notificacoes()[1] == n
    # Os novos 3 e 4 e a queda do 1; o 5 (renovado, D98) e o reaparecido do 2 ficam fora.
    assert n.como_dict() == {
        "title": "Aluguel em Santos",
        "body": "2 imóveis novos e 1 queda de preço",
        "tag": f"mon-{eventos}",
        "data": {"url": f"/?monitoramento={eventos}", "type": "novidades"},
    }
    # Tudo o que estava na fila foi marcado (inclusive o reaparecido); o renovado nunca entra.
    for tipo, codigo in (("novo", "3"), ("novo", "4"), ("queda_preco", "1"), ("reaparecido", "2")):
        assert _evento(conn, eventos, tipo, codigo)["notificado_em"] == iso_z(T_AVISO)
    assert _evento(conn, eventos, "novo", "5")["notificado_em"] is None

    # Nada é reenviado na execução seguinte.
    assert await _notificador(conn, canal).apos_execucao(eventos) is None
    assert len(canal.envios) == 2


async def test_so_reaparecido_e_novo_renovado_nao_notificam(
    rodar: Rodar, item: FabricaItem, conn: sqlite3.Connection, mon: int
) -> None:
    rodar([item("1")], minutos=0)
    rodar([item("1"), item("5", atributos={"renovado_ha_s": 60})], minutos=60)
    _reaparecido(conn, mon, "1")
    canal = CanalFalso()
    _inscreve(conn, "https://push.test/a")

    assert await _notificador(conn, canal).apos_execucao(mon) is None
    assert canal.envios == []
    assert _evento(conn, mon, "reaparecido", "1")["notificado_em"] == iso_z(T_AVISO)
    assert _evento(conn, mon, "novo", "5")["notificado_em"] is None


async def test_monitoramento_com_notificar_desligado_fica_de_fora(
    conn: sqlite3.Connection, eventos: int
) -> None:
    atualizar_monitoramento(conn, eventos, agora=T0, notificar=False)
    canal = CanalFalso()
    _inscreve(conn, "https://push.test/a")

    assert await _notificador(conn, canal).apos_execucao(eventos) is None
    assert canal.envios == []
    pendentes = conn.execute("SELECT COUNT(*) FROM evento WHERE notificado_em IS NULL")
    assert pendentes.fetchone()[0] == 5


@pytest.mark.parametrize("com_chave", [True, False])
async def test_marca_notificado_sem_inscricao_ou_sem_chave(
    conn: sqlite3.Connection, eventos: int, com_chave: bool
) -> None:
    canal = CanalFalso()
    if com_chave:
        notificador = _notificador(conn, canal)  # sem inscrição
    else:
        _inscreve(conn, "https://push.test/a")
        notificador = _notificador(conn, None)  # sem chave: push desligado
    assert not com_chave or notificador.ligado

    r = await notificador.apos_execucao(eventos)
    assert r is None or (r.enviadas, r.falhas) == (0, 0)
    assert canal.envios == []
    marcados = conn.execute(
        "SELECT COUNT(*) FROM evento WHERE notificado_em = ?", (iso_z(T_AVISO),)
    )
    assert marcados.fetchone()[0] == 4  # 3, 4, a queda do 1 e o reaparecido


async def test_um_evento_so_descreve_o_anuncio(
    rodar: Rodar, item: FabricaItem, conn: sqlite3.Connection, mon: int
) -> None:
    rodar([item("1")], minutos=0)
    rodar([item("1"), item("2", titulo="Casa com quintal")], minutos=60)
    canal = CanalFalso()
    _inscreve(conn, "https://push.test/a")
    await _notificador(conn, canal).apos_execucao(mon)
    rodar(
        [
            item("1", preco_aluguel_cent=290050, total_mensal_cent=350050),
            item("2", titulo="Casa com quintal"),
        ],
        minutos=120,
    )
    await _notificador(conn, canal).apos_execucao(mon)

    assert [n.corpo for n in canal.notificacoes()] == [
        "Imóvel novo: Casa com quintal, R$ 3.000",
        "Preço caiu: Apartamento 1, de R$ 3.000 para R$ 2.900,50",
    ]


# ---------------------------------------------------------------- desfecho dos envios


async def test_desfecho_de_cada_envio(conn: sqlite3.Connection, eventos: int) -> None:
    ok, sumiu, nao_existe, erro, quebra = (f"https://push.test/{x}" for x in "abcde")
    _inscreve(conn, ok, sumiu, nao_existe, erro, quebra)
    conn.execute("UPDATE push_assinatura SET falhas_consecutivas = 3 WHERE endpoint = ?", (ok,))
    canal = CanalFalso(
        respostas={
            sumiu: ResultadoEnvio(ok=False, status_http=410),
            nao_existe: ResultadoEnvio(ok=False, status_http=404),
            erro: ResultadoEnvio(ok=False, status_http=500, erro="erro do servidor"),
        },
        erros={quebra: RuntimeError("rede caiu")},
    )
    r = await _notificador(conn, canal).apos_execucao(eventos)

    assert r is not None and (r.enviadas, r.falhas) == (1, 4)
    estado = {
        a.endpoint: (a.ativa, a.falhas_consecutivas, a.ultimo_envio_ok_em)
        for a in listar_assinaturas(conn, so_ativas=False)
    }
    assert estado == {
        ok: (True, 0, iso_z(T_AVISO)),  # sucesso zera e grava o último envio
        sumiu: (False, 0, None),  # 410 desativa
        nao_existe: (False, 0, None),  # 404 desativa
        erro: (True, 1, None),  # outra falha soma
        quebra: (True, 1, None),  # erro do canal também soma, sem derrubar nada
    }
    r2 = await _notificador(conn, canal).enviar_teste()
    assert (r2.enviadas, r2.falhas) == (1, 2)
    assert [i.endpoint for i, _ in canal.envios[-3:]] == [ok, erro, quebra]


async def test_envio_roda_fora_do_laco(conn: sqlite3.Connection, eventos: int) -> None:
    canal = CanalFalso()
    _inscreve(conn, "https://push.test/a", "https://push.test/b")
    await _notificador(conn, canal).apos_execucao(eventos)
    assert len(canal.threads) == 2
    assert threading.get_ident() not in canal.threads


# ---------------------------------------------------------------- agendador


async def test_agendador_notifica_depois_de_cada_execucao(
    rodar: Rodar, item: FabricaItem, conn: sqlite3.Connection, mon: int
) -> None:
    class EscalonadorFalso:
        def add_job(self, func: Callable[..., Any], trigger: Any, **opcoes: Any) -> None: ...
        def remove_job(self, job_id: str) -> None: ...

    lotes = iter([[item("1")], [item("1"), item("2")], [item("1"), item("2")]])
    minutos = iter([0, 60, 120])

    async def executa(c: sqlite3.Connection, mon_id: int, **_: Any) -> Any:
        """No lugar do motor: grava a verificação com os itens do lote."""
        return rodar(next(lotes), minutos=next(minutos), monitoramento=mon_id)

    canal = CanalFalso()
    _inscreve(conn, "https://push.test/a")
    ag = Agendador(
        conn,
        EscalonadorFalso(),
        agora=lambda: T0,
        executar=executa,
        notificador=_notificador(conn, canal, TEXTOS_PADRAO),
    )
    await ag.executar_manual(mon)  # linha de base: nenhum evento, nada enviado
    assert canal.envios == []
    await ag.executar_manual(mon)  # o 2 é novidade
    assert [(n.titulo, n.corpo) for n in canal.notificacoes()] == [
        ("Aluguel em Santos", "1 novidade")
    ]
    await ag.disparar(mon)  # agendada, sem nada novo: nada enviado
    assert len(canal.envios) == 1


async def test_falha_da_notificacao_nao_derruba_a_execucao(
    conn: sqlite3.Connection, eventos: int
) -> None:
    def textos_quebrados(_: str) -> TextosNotificacao:
        raise RuntimeError("textos fora do ar")

    canal = CanalFalso()
    _inscreve(conn, "https://push.test/a")
    notificador = Notificador(conn, canal, textos=textos_quebrados, agora=lambda: T_AVISO)
    assert await notificador.apos_execucao(eventos) is None
    assert canal.envios == []


# ---------------------------------------------------------------- disjuntor (fonte bloqueada)


def _estado(estado: str, aberto_ate: float | None = None) -> EstadoDisjuntor:
    return EstadoDisjuntor(estado=estado, aberto_ate=aberto_ate)  # type: ignore[arg-type]


def test_aviso_so_na_transicao_de_fechado_para_aberto(
    conn: sqlite3.Connection, catalogo: dict[str, int]
) -> None:
    avisos: list[str] = []
    store = SqliteHealthStore(conn, agora=lambda: T0.timestamp(), ao_abrir_disjuntor=avisos.append)
    ate = T0.timestamp() + 1800
    store.salva_disjuntor("olx-imoveis", _estado("aberto", ate))  # sem linha -> aberto: avisa
    store.salva_disjuntor("olx-imoveis", _estado("aberto", ate))  # continua aberto
    store.salva_disjuntor("olx-imoveis", _estado("meio_aberto", ate))
    store.salva_disjuntor("olx-imoveis", _estado("aberto", ate + 3600))  # a sonda falhou
    store.salva_disjuntor("olx-imoveis", _estado("fechado"))
    store.salva_disjuntor("olx-imoveis", _estado("fechado"))
    store.salva_disjuntor("olx-imoveis", _estado("aberto", ate))  # novo bloqueio: avisa
    store.salva_disjuntor("outra-fonte", _estado("fechado"))
    assert avisos == ["olx-imoveis", "olx-imoveis"]


def test_erro_no_aviso_nao_chega_ao_motor(
    conn: sqlite3.Connection, catalogo: dict[str, int]
) -> None:
    def quebra(_: str) -> None:
        raise RuntimeError("falhou")

    store = SqliteHealthStore(conn, ao_abrir_disjuntor=quebra)
    store.salva_disjuntor("olx-imoveis", _estado("aberto", T0.timestamp() + 60))
    assert store.disjuntor("olx-imoveis").estado == "aberto"


async def test_fonte_bloqueada_notifica_na_hora_e_fora_da_fila(
    conn: sqlite3.Connection, eventos: int
) -> None:
    canal = CanalFalso()
    _inscreve(conn, "https://push.test/a")
    notificador = _notificador(conn, canal)
    notificador.fonte_bloqueada("olx-imoveis")
    await notificador.aguardar()

    assert [n.como_dict() for n in canal.notificacoes()] == [
        {
            "title": "Fonte bloqueada: OLX Imóveis",
            "body": canal.notificacoes()[0].corpo,
            "tag": "fonte-olx-imoveis",
            "data": {"url": "/", "type": "fonte_bloqueada"},
        }
    ]
    pendentes = conn.execute("SELECT COUNT(*) FROM evento WHERE notificado_em IS NULL")
    assert pendentes.fetchone()[0] == 5  # a fila de eventos não foi tocada


def test_fonte_bloqueada_sem_laco_ou_sem_chave_nao_envia(
    conn: sqlite3.Connection, catalogo: dict[str, int]
) -> None:
    canal = CanalFalso()
    _inscreve(conn, "https://push.test/a")
    _notificador(conn, canal).fonte_bloqueada("olx-imoveis")  # sem laço em execução
    _notificador(conn, None).fonte_bloqueada("olx-imoveis")  # push desligado
    assert canal.envios == []


async def test_disjuntor_aberto_pelo_motor_avisa_uma_vez(
    conn: sqlite3.Connection, novo_livros: NovoLivros, livros: VerticalRegistrada
) -> None:
    mon = novo_livros()
    canal = CanalFalso()
    _inscreve(conn, "https://push.test/a")
    notificador = _notificador(conn, canal)
    relogio = _Relogio()
    store = SqliteHealthStore(
        conn, agora=relogio.agora, ao_abrir_disjuntor=notificador.fonte_bloqueada
    )
    for minutos in (10, 20, 30):  # dois 403 abrem o disjuntor (limite 2); a 3ª é pulada
        momento = T0 + timedelta(minutes=minutos)
        await executar_monitoramento_async(
            conn,
            mon,
            origem="agendada",
            agora=momento,
            fetcher=FakeFetcher({URL_A: "bloqueado"}, status=403),
            vertical=livros,
            clock=lambda m=momento: m,  # type: ignore[misc]
            relogio=relogio,
            rng=Random(1),  # noqa: S311
            store=store,
        )
    await notificador.aguardar()
    assert [n.tag for n in canal.notificacoes()] == ["fonte-loja-a"]


class _Relogio:
    t = T0.timestamp()

    def agora(self) -> float:
        return self.t

    async def dormir(self, s: float) -> None:
        self.t += s


def _pagina(*ids: int) -> str:
    livros = ",".join(f'{{\\"bookId\\":{i},\\"title\\":\\"Livro {i}\\"}}' for i in ids)
    return (
        '<html><body><script>self.__next_f.push([1,"{\\"page\\":{\\"totalBooks\\":'
        f'{len(ids)},\\"books\\":[{livros}]}}}}"])</script></body></html>'
    )


# ---------------------------------------------------------------- textos


def test_textos_pluralizacao_e_juncao() -> None:
    def ev(tipo: str, n: int) -> list[EventoTexto]:
        return [EventoTexto(tipo, f"Anúncio {i}") for i in range(n)]

    assert corpo_novidades(TEXTOS, "M", ev("novo", 2)) == "2 imóveis novos"
    assert corpo_novidades(TEXTOS, "M", ev("queda_preco", 3)) == "3 quedas de preço"
    assert (
        corpo_novidades(TEXTOS, "M", ev("novo", 1) + ev("queda_preco", 1))
        == "1 imóvel novo e 1 queda de preço"
    )
    # Sem texto de um evento só, vale a contagem no singular.
    assert corpo_novidades(TEXTOS_PADRAO, "M", ev("novo", 1)) == "1 novidade"
    assert corpo_novidades(TEXTOS_PADRAO, "M", ev("novo", 4)) == "4 novidades"


def test_preco_nulo_nao_derruba_o_texto() -> None:
    assert corpo_novidades(TEXTOS, "M", [EventoTexto("novo", "Casa")]) == (
        "Imóvel novo: Casa, sem preço"
    )
    for dados in (None, {}, {"de_cent": None, "para_cent": "x"}, {"de_cent": 100000}):
        corpo = corpo_novidades(TEXTOS, "M", [EventoTexto("queda_preco", "Casa", dados=dados)])
        assert corpo.startswith("Preço caiu: Casa, de ")
        assert "sem preço" in corpo


def test_formata_reais() -> None:
    assert formata_reais(250000, "-") == "R$ 2.500"
    assert formata_reais(123456789, "-") == "R$ 1.234.567,89"
    assert formata_reais(5, "-") == "R$ 0,05"
    assert formata_reais(None, "nada") == "nada"
    assert formata_reais(True, "nada") == "nada"
    assert formata_reais("100", "nada") == "nada"


def test_textos_invalidos_sao_recusados_na_leitura(tmp_path: Path) -> None:
    with pytest.raises(TextosError, match="marcadores aceitos"):
        textos_de_dados({"um_novo": "{anuncio} {quartos}"})
    with pytest.raises(TextosError, match="chaves desconhecidas"):
        textos_de_dados({"titlo": "x"})
    with pytest.raises(TextosError, match="um e varios"):
        textos_de_dados({"novos": "x"})
    with pytest.raises(TextosError, match="preco.campos"):
        textos_de_dados({"preco": {"campos": "preco_aluguel_cent"}})
    arquivo = tmp_path / "notificacao.yaml"
    arquivo.write_text("titulo: [", encoding="utf-8")
    with pytest.raises(TextosError, match="YAML malformado"):
        carregar_textos(arquivo)
    arquivo.write_text("novos: {um: '1 livro'}\n", encoding="utf-8")
    t = carregar_textos(arquivo)  # o que falta vem do padrão
    assert (t.novos.um, t.novos.varios, t.titulo) == ("1 livro", "{n} novidades", "{monitoramento}")


def test_sem_arquivo_de_textos_vale_o_padrao_da_plataforma() -> None:
    # `livros` não está instalada por entry point: sem vertical, sem arquivo.
    assert textos_da_vertical("vertical-que-nao-existe") is TEXTOS_PADRAO


# ---------------------------------------------------------------- VAPID e Web Push


def _b64(texto: str) -> bytes:
    return base64.urlsafe_b64decode(texto + "=" * (-len(texto) % 4))


def test_gerar_vapid_imprime_par_valido(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["gerar-vapid"]) == 0
    linhas = capsys.readouterr().out.splitlines()
    assert len(linhas) == 2 and linhas[0].startswith("IMOVEIS_VAPID_PRIVATE_KEY=")
    privada = linhas[0].split("=", 1)[1]
    publica = linhas[1].rsplit(" ", 1)[1]
    assert "=" not in privada + publica  # base64url sem preenchimento
    assert len(_b64(privada)) == 32
    assert len(_b64(publica)) == 65 and _b64(publica)[0] == 4
    assert chave_publica_vapid(privada) == publica  # a pública é derivada da privada
    assert gerar_par_vapid()[0] != privada


def test_confere_vapid() -> None:
    privada, publica = gerar_par_vapid()
    base = Config(db_path=Path("x.db"))
    assert confere_vapid(base) is None
    ok = Config(db_path=Path("x.db"), vapid_private_key=privada, vapid_subject="mailto:a@b.com")
    assert confere_vapid(ok) == publica
    with pytest.raises(ConfigError, match="IMOVEIS_VAPID_PRIVATE_KEY"):
        confere_vapid(Config(db_path=Path("x.db"), vapid_private_key="lixo", vapid_subject="x"))
    with pytest.raises(ConfigError, match="IMOVEIS_VAPID_SUBJECT"):
        confere_vapid(Config(db_path=Path("x.db"), vapid_private_key=privada))
    lido = Config.do_ambiente(
        {"IMOVEIS_VAPID_PRIVATE_KEY": f" {privada} ", "IMOVEIS_VAPID_SUBJECT": "https://x.test"}
    )
    assert (lido.vapid_private_key, lido.vapid_subject) == (privada, "https://x.test")
    assert privada not in repr(lido)


def test_servir_e_agendador_recusam_chave_vapid_invalida(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("IMOVEIS_API_TOKEN", "k" * 40)
    monkeypatch.setenv("IMOVEIS_VAPID_PRIVATE_KEY", "nao-e-chave")
    monkeypatch.setenv("IMOVEIS_VAPID_SUBJECT", "mailto:a@b.com")
    db = str(tmp_path / "x.db")
    assert cli.main(["--db", db, "servir"]) == 1
    assert "IMOVEIS_VAPID_PRIVATE_KEY" in capsys.readouterr().err
    assert cli.main(["--db", db, "agendador"]) == 1
    assert "IMOVEIS_VAPID_PRIVATE_KEY" in capsys.readouterr().err


def test_notificador_da_config(conn: sqlite3.Connection) -> None:
    desligado = Notificador.da_config(conn, Config(db_path=Path("x.db")))
    assert not desligado.ligado and desligado.chave_publica is None
    privada, publica = gerar_par_vapid()
    ligado = Notificador.da_config(
        conn,
        Config(db_path=Path("x.db"), vapid_private_key=privada, vapid_subject="mailto:a@b.com"),
    )
    assert isinstance(ligado.canal, WebPushChannel) and ligado.chave_publica == publica


class _Resposta:
    def __init__(self, status: int) -> None:
        self.status_code = status
        self.reason = "x"
        self.text = ""
        self.headers: dict[str, str] = {}


class _Sessao:
    """``requests_session`` falsa: guarda o pedido e responde com ``status`` (ou levanta)."""

    def __init__(self, status: int = 201, erro: Exception | None = None) -> None:
        self.status = status
        self.erro = erro
        self.pedidos: list[dict[str, Any]] = []

    def post(self, url: str, **kw: Any) -> _Resposta:
        self.pedidos.append({"url": url, **kw})
        if self.erro is not None:
            raise self.erro
        return _Resposta(self.status)


def _inscricao_real() -> Inscricao:
    """Chaves de um "navegador" geradas aqui: o pywebpush consegue cifrar para elas."""
    navegador = Vapid()
    navegador.generate_keys()
    n = navegador.public_key.public_numbers()
    ponto = b"\x04" + n.x.to_bytes(32, "big") + n.y.to_bytes(32, "big")
    p256dh = base64.urlsafe_b64encode(ponto).decode().rstrip("=")
    auth = base64.urlsafe_b64encode(os.urandom(16)).decode().rstrip("=")
    return Inscricao("https://push.servico.test/abc", p256dh, auth)


NOTIFICACAO = Notificacao("Título", "Corpo", "mon-1", "/?monitoramento=1", "novidades")


def test_webpush_cifra_assina_e_entrega_sem_rede() -> None:
    privada, publica = gerar_par_vapid()
    sessao = _Sessao(201)
    canal = WebPushChannel(privada, "mailto:a@b.com", sessao=sessao)
    r = canal.enviar(_inscricao_real(), NOTIFICACAO)

    assert r == ResultadoEnvio(ok=True, status_http=201)
    (pedido,) = sessao.pedidos
    assert pedido["url"] == "https://push.servico.test/abc"
    cabecalhos = {k.lower(): str(v) for k, v in pedido["headers"].items()}
    assert cabecalhos["authorization"].startswith("vapid t=")
    assert cabecalhos["authorization"].endswith(f",k={publica}")
    assert cabecalhos["ttl"] == "86400"
    assert cabecalhos["content-encoding"] == "aes128gcm"
    assert isinstance(pedido["data"], bytes) and b"mon-1" not in pedido["data"]  # cifrado
    assert pedido["timeout"] == 10.0


@pytest.mark.parametrize("status", [404, 410, 429, 500])
def test_webpush_resposta_de_erro(status: int) -> None:
    privada, _ = gerar_par_vapid()
    canal = WebPushChannel(privada, "mailto:a@b.com", sessao=_Sessao(status))
    r = canal.enviar(_inscricao_real(), NOTIFICACAO)
    assert (r.ok, r.status_http, r.inscricao_morta) == (False, status, status in (404, 410))


def test_webpush_erro_de_rede_ou_de_chave_nao_escapa() -> None:
    privada, _ = gerar_par_vapid()
    canal = WebPushChannel(privada, "mailto:a@b.com", sessao=_Sessao(erro=OSError("sem rede")))
    r = canal.enviar(_inscricao_real(), NOTIFICACAO)
    assert (r.ok, r.status_http) == (False, None) and "sem rede" in (r.erro or "")
    ruim = Inscricao("https://push.servico.test/abc", "chave-ruim", "auth")
    assert not canal.enviar(ruim, NOTIFICACAO).ok
