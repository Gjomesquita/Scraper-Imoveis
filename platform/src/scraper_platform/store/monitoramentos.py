"""Monitoramentos: CRUD mínimo e as fontes escolhidas (I10, D77, D103 item 2)."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from scraper_platform.db.conexao import transacao
from scraper_platform.tempo import iso_z

QUEDA_MIN_CENT_PADRAO = 100
SUMICO_APOS_PADRAO = 3
ESTADOS_MONITORAMENTO = ("ativo", "pausado", "arquivado")


@dataclass(frozen=True)
class OpcoesMonitoramento:
    """``opcoes_json`` (D103, item 2): tolerância de queda de preço e janela de sumiço."""

    queda_min_cent: int = QUEDA_MIN_CENT_PADRAO
    sumico_apos: int = SUMICO_APOS_PADRAO

    def __post_init__(self) -> None:
        for nome in ("queda_min_cent", "sumico_apos"):
            valor = getattr(self, nome)
            if isinstance(valor, bool) or not isinstance(valor, int):
                raise ValueError(f"opcoes.{nome} deve ser inteiro")
        if self.queda_min_cent < 1:
            raise ValueError("opcoes.queda_min_cent deve ser pelo menos 1 centavo")
        if self.sumico_apos < 1:
            raise ValueError("opcoes.sumico_apos deve ser pelo menos 1")

    @classmethod
    def de_json(cls, texto: str | Mapping[str, Any]) -> OpcoesMonitoramento:
        """Lê e valida ``opcoes_json``; chave desconhecida é recusada (o objeto é fechado)."""
        bruto = json.loads(texto) if isinstance(texto, str) else dict(texto)
        if not isinstance(bruto, dict):
            raise ValueError("opcoes_json deve ser um objeto")
        desconhecidas = set(bruto) - {"queda_min_cent", "sumico_apos"}
        if desconhecidas:
            raise ValueError(f"opcoes_json com chaves desconhecidas: {sorted(desconhecidas)}")
        return cls(**bruto)

    def como_json(self) -> str:
        return json.dumps(
            {"queda_min_cent": self.queda_min_cent, "sumico_apos": self.sumico_apos},
            sort_keys=True,
            separators=(",", ":"),
        )


@dataclass(frozen=True)
class NovoMonitoramento:
    vertical_slug: str
    titulo: str
    frequencia_min: int
    #: Já validados pelo modelo da vertical; ``None`` é descartado (``exclude_none``, D77).
    parametros: Mapping[str, Any]
    hora_diario_min: int | None = None
    notificar: bool = True
    opcoes: OpcoesMonitoramento = field(default_factory=OpcoesMonitoramento)
    #: Slugs das fontes; vazio = todas as fontes da vertical (I10).
    fontes: Sequence[str] = ()
    parametros_versao: int = 1
    referencia_cidade: str | None = None
    referencia_uf: str | None = None


@dataclass(frozen=True)
class Monitoramento:
    id: int
    vertical_id: int
    vertical_slug: str
    titulo: str
    estado: str
    frequencia_min: int
    hora_diario_min: int | None
    notificar: bool
    parametros: dict[str, Any]
    parametros_versao: int
    opcoes: OpcoesMonitoramento
    referencia_cidade: str | None
    referencia_uf: str | None
    ultima_execucao_em: str | None
    ultima_falha_em: str | None
    ultima_falha_msg: str | None
    criado_em: str
    atualizado_em: str


def sem_nulos(valor: Any) -> Any:
    """Remove ``None`` de objetos aninhados (equivale ao ``exclude_none`` do Pydantic, D77)."""
    if isinstance(valor, Mapping):
        return {k: sem_nulos(v) for k, v in valor.items() if v is not None}
    if isinstance(valor, list | tuple):
        return [sem_nulos(v) for v in valor if v is not None]
    return valor


def _parametros_json(parametros: Mapping[str, Any]) -> str:
    try:
        return json.dumps(
            sem_nulos(parametros), sort_keys=True, ensure_ascii=False, separators=(",", ":")
        )
    except TypeError as exc:
        raise ValueError(f"parametros não serializáveis em JSON: {exc}") from exc


_COLUNAS = (
    "m.id, m.vertical_id, v.slug AS vertical_slug, m.titulo, m.estado, m.frequencia_min,"
    " m.hora_diario_min, m.notificar, m.parametros_json, m.parametros_versao, m.opcoes_json,"
    " m.referencia_cidade, m.referencia_uf, m.ultima_execucao_em, m.ultima_falha_em,"
    " m.ultima_falha_msg, m.criado_em, m.atualizado_em"
)


def _de_linha(linha: sqlite3.Row) -> Monitoramento:
    return Monitoramento(
        id=linha["id"],
        vertical_id=linha["vertical_id"],
        vertical_slug=linha["vertical_slug"],
        titulo=linha["titulo"],
        estado=linha["estado"],
        frequencia_min=linha["frequencia_min"],
        hora_diario_min=linha["hora_diario_min"],
        notificar=bool(linha["notificar"]),
        parametros=json.loads(linha["parametros_json"]),
        parametros_versao=linha["parametros_versao"],
        opcoes=OpcoesMonitoramento.de_json(linha["opcoes_json"]),
        referencia_cidade=linha["referencia_cidade"],
        referencia_uf=linha["referencia_uf"],
        ultima_execucao_em=linha["ultima_execucao_em"],
        ultima_falha_em=linha["ultima_falha_em"],
        ultima_falha_msg=linha["ultima_falha_msg"],
        criado_em=linha["criado_em"],
        atualizado_em=linha["atualizado_em"],
    )


def criar_monitoramento(
    conn: sqlite3.Connection, novo: NovoMonitoramento, *, agora: datetime
) -> int:
    """Cria o monitoramento e as linhas de ``monitoramento_fonte`` numa transação."""
    t = iso_z(agora)
    with transacao(conn):
        vertical = conn.execute(
            "SELECT id FROM vertical WHERE slug = ?", (novo.vertical_slug,)
        ).fetchone()
        if vertical is None:
            raise LookupError(f"vertical {novo.vertical_slug!r} não está no catálogo")
        mon_id = int(
            conn.execute(
                "INSERT INTO monitoramento (vertical_id, titulo, frequencia_min, hora_diario_min,"
                " notificar, parametros_json, parametros_versao, opcoes_json, referencia_cidade,"
                " referencia_uf, criado_em, atualizado_em) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    vertical["id"],
                    novo.titulo,
                    novo.frequencia_min,
                    novo.hora_diario_min,
                    int(novo.notificar),
                    _parametros_json(novo.parametros),
                    novo.parametros_versao,
                    novo.opcoes.como_json(),
                    novo.referencia_cidade,
                    novo.referencia_uf,
                    t,
                    t,
                ),
            ).lastrowid
            or 0
        )
        _grava_fontes(conn, mon_id, novo.fontes)
    return mon_id


def _grava_fontes(conn: sqlite3.Connection, mon_id: int, slugs: Sequence[str]) -> None:
    conn.execute("DELETE FROM monitoramento_fonte WHERE monitoramento_id = ?", (mon_id,))
    for slug in dict.fromkeys(slugs):
        fonte = conn.execute("SELECT id FROM fonte WHERE slug = ?", (slug,)).fetchone()
        if fonte is None:
            raise LookupError(f"fonte {slug!r} não está no catálogo")
        # O gatilho do banco recusa fonte de outra vertical (I10).
        conn.execute(
            "INSERT INTO monitoramento_fonte (monitoramento_id, fonte_id) VALUES (?, ?)",
            (mon_id, fonte["id"]),
        )


def definir_fontes(
    conn: sqlite3.Connection, monitoramento_id: int, slugs: Sequence[str], *, agora: datetime
) -> None:
    """Troca as fontes escolhidas; lista vazia = todas as fontes da vertical (I10)."""
    with transacao(conn):
        if obter_monitoramento(conn, monitoramento_id) is None:
            raise LookupError(f"monitoramento {monitoramento_id} não existe")
        _grava_fontes(conn, monitoramento_id, slugs)
        conn.execute(
            "UPDATE monitoramento SET atualizado_em = ? WHERE id = ?",
            (iso_z(agora), monitoramento_id),
        )


def obter_monitoramento(conn: sqlite3.Connection, monitoramento_id: int) -> Monitoramento | None:
    linha = conn.execute(
        f"SELECT {_COLUNAS} FROM monitoramento m JOIN vertical v ON v.id = m.vertical_id"  # noqa: S608
        " WHERE m.id = ?",
        (monitoramento_id,),
    ).fetchone()
    return _de_linha(linha) if linha is not None else None


def listar_monitoramentos(
    conn: sqlite3.Connection,
    *,
    estado: str | None = None,
    limite: int | None = None,
    deslocamento: int = 0,
) -> list[Monitoramento]:
    """Monitoramentos em ordem de ``id``; ``limite`` e ``deslocamento`` paginam (D112 item 6)."""
    consulta = f"SELECT {_COLUNAS} FROM monitoramento m JOIN vertical v ON v.id = m.vertical_id"  # noqa: S608
    args: list[Any] = []
    if estado is not None:
        consulta += " WHERE m.estado = ?"
        args.append(estado)
    consulta += " ORDER BY m.id LIMIT ? OFFSET ?"
    args += [-1 if limite is None else limite, deslocamento]
    return [_de_linha(r) for r in conn.execute(consulta, args)]


_SEM_VALOR: Any = object()


def atualizar_monitoramento(
    conn: sqlite3.Connection,
    monitoramento_id: int,
    *,
    agora: datetime,
    titulo: str | Any = _SEM_VALOR,
    estado: str | Any = _SEM_VALOR,
    frequencia_min: int | Any = _SEM_VALOR,
    hora_diario_min: int | None | Any = _SEM_VALOR,
    notificar: bool | Any = _SEM_VALOR,
    parametros: Mapping[str, Any] | Any = _SEM_VALOR,
    opcoes: OpcoesMonitoramento | Any = _SEM_VALOR,
    referencia_cidade: str | None | Any = _SEM_VALOR,
    referencia_uf: str | None | Any = _SEM_VALOR,
    fontes: Sequence[str] | Any = _SEM_VALOR,
) -> None:
    """Atualiza só os campos passados. Mudar ``parametros`` não apaga o histórico.

    ``fontes`` troca as fontes escolhidas (como ``definir_fontes``) na **mesma transação** dos
    demais campos (D113 item 2): se o ``UPDATE`` falhar num ``CHECK``, as fontes não mudam.
    """
    if estado is not _SEM_VALOR and estado not in ESTADOS_MONITORAMENTO:
        raise ValueError(f"estado inválido: {estado!r}")
    campos: dict[str, Any] = {}
    if titulo is not _SEM_VALOR:
        campos["titulo"] = titulo
    if estado is not _SEM_VALOR:
        campos["estado"] = estado
    if frequencia_min is not _SEM_VALOR:
        campos["frequencia_min"] = frequencia_min
    if hora_diario_min is not _SEM_VALOR:
        campos["hora_diario_min"] = hora_diario_min
    if notificar is not _SEM_VALOR:
        campos["notificar"] = int(notificar)
    if parametros is not _SEM_VALOR:
        campos["parametros_json"] = _parametros_json(parametros)
    if opcoes is not _SEM_VALOR:
        campos["opcoes_json"] = opcoes.como_json()
    if referencia_cidade is not _SEM_VALOR:
        campos["referencia_cidade"] = referencia_cidade
    if referencia_uf is not _SEM_VALOR:
        campos["referencia_uf"] = referencia_uf
    campos["atualizado_em"] = iso_z(agora)
    atribuicoes = ", ".join(f"{c} = ?" for c in campos)  # nomes fixos acima, nunca do usuário
    with transacao(conn):
        existe = conn.execute(
            "SELECT 1 FROM monitoramento WHERE id = ?", (monitoramento_id,)
        ).fetchone()
        if existe is None:
            raise LookupError(f"monitoramento {monitoramento_id} não existe")
        if fontes is not _SEM_VALOR:
            _grava_fontes(conn, monitoramento_id, fontes)
        conn.execute(
            f"UPDATE monitoramento SET {atribuicoes} WHERE id = ?",  # noqa: S608
            (*campos.values(), monitoramento_id),
        )


def excluir_monitoramento(conn: sqlite3.Connection, monitoramento_id: int) -> bool:
    """Apaga o monitoramento e, em cascata, fontes escolhidas, verificações, presença, marcas e
    eventos. ``anuncio`` e ``oferta`` ficam (são globais) e saem pela retenção."""
    with transacao(conn):
        return (
            conn.execute("DELETE FROM monitoramento WHERE id = ?", (monitoramento_id,)).rowcount > 0
        )


def fontes_do_monitoramento(conn: sqlite3.Connection, monitoramento_id: int) -> list[str]:
    """Slugs das fontes do monitoramento; sem linhas = todas as ativas da vertical (I10)."""
    escolhidas = [
        r["slug"]
        for r in conn.execute(
            "SELECT f.slug FROM monitoramento_fonte mf JOIN fonte f ON f.id = mf.fonte_id"
            " WHERE mf.monitoramento_id = ? ORDER BY f.slug",
            (monitoramento_id,),
        )
    ]
    if escolhidas:
        return escolhidas
    return [
        r["slug"]
        for r in conn.execute(
            "SELECT f.slug FROM fonte f JOIN monitoramento m ON m.vertical_id = f.vertical_id"
            " WHERE m.id = ? AND f.ativa = 1 ORDER BY f.slug",
            (monitoramento_id,),
        )
    ]


def fontes_escolhidas(conn: sqlite3.Connection, monitoramento_id: int) -> list[str]:
    """Slugs das linhas de ``monitoramento_fonte``; vazio = todas as fontes da vertical (I10).

    Diferente de ``fontes_do_monitoramento``, não expande o "todas" nem filtra as inativas:
    é o que a pessoa escolheu.
    """
    return [
        r["slug"]
        for r in conn.execute(
            "SELECT f.slug FROM monitoramento_fonte mf JOIN fonte f ON f.id = mf.fonte_id"
            " WHERE mf.monitoramento_id = ? ORDER BY f.slug",
            (monitoramento_id,),
        )
    ]
