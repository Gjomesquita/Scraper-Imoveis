"""``HealthStore`` sobre SQLite (D106, D109): o estado de saúde sobrevive ao reinício.

O que vai para o banco (D106 item 1):

- espaçamento por domínio em ``dominio``: ``multiplicador``, ``proxima_em`` e ``sequencia_ok``
  (``EstadoPacer.sucessos_seguidos``); a linha é criada quando falta (item 4);
- disjuntor por fonte em ``fonte_saude``: ``estado``, ``falhas_json``, ``aberturas`` e
  ``aberto_ate``. Este store é o único que escreve essas colunas (item 6); o fim da run grava só
  ``ultimo_tipo``, ``ultimo_ok_em`` e ``ultima_falha_em``;
- cada requisição em ``requisicao_log``, no momento em que termina (``conclui_requisicao``,
  D109 item 4).

Fica só em memória, refeito ao reiniciar (D106 item 3): o piso do ``Crawl-delay``
(``EstadoPacer.piso_s``), o ``sondando`` do meio-aberto e o cache do robots.txt. As travas por
domínio também são da memória: valem dentro de um laço de eventos (D107). O orçamento por hora
(``registra_requisicao``/``requisicoes_desde``) é contado em memória, como no
``MemoriaHealthStore``: a D106 não o lista entre as colunas do banco e ``requisicao_log`` não
guarda o domínio.

Aviso de fonte bloqueada (D124 item 4, D35 S2-10): com ``ao_abrir_disjuntor``, o store o chama
com o slug da fonte quando o disjuntor passa de fechado (ou de linha nenhuma) para aberto,
depois de gravar. Volta de meio aberto para aberto (a sonda falhou) não chama de novo: é o
mesmo bloqueio. Erro na chamada fica no log e nunca chega ao motor.

Instantes: epoch UTC em ``float`` no motor; no banco, texto UTC com ``Z`` arredondado **para
cima** ao segundo (D106 item 2). Cada leitura de estado relê o banco (a fonte da verdade); cada
``salva_*`` grava na hora, numa instrução só (atômica sem transação explícita).
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import sqlite3
import time
from collections import deque
from collections.abc import Callable
from typing import Any

from scraper_engine import (
    EstadoDisjuntor,
    EstadoPacer,
    Requisicao,
    RobotsEmCache,
)

from scraper_platform.tempo import epoch_de_iso, iso_z_teto

log = logging.getLogger("scraper_platform.saude")

#: Valor de ``estado_saude`` nas estatísticas da run com este store (D106 item 5).
ESTADO_SAUDE_SQLITE = "sqlite"

_TIPOS = frozenset(
    {
        "ok",
        "network",
        "rate_limited",
        "blocked",
        "server_error",
        "client_error",
        "unexpected_redirect",
        "payload_missing",
        "layout_broken",
    }
)
_ESTADOS = frozenset({"fechado", "aberto", "meio_aberto"})
#: O ``CHECK`` de ``dominio.host`` na migração.
_HOST = re.compile(r"[a-z0-9.-]+")


def normaliza_host(host: str) -> str:
    """Host como a migração aceita (D106 item 4): minúsculas, sem ponto final, ASCII (IDNA).

    Levanta ``ValueError`` se ainda assim não passar no ``CHECK`` de ``dominio.host``.
    """
    h = host.strip().lower().rstrip(".")
    if not h.isascii():
        h = h.encode("idna").decode("ascii")
    if not h or not _HOST.fullmatch(h) or ".." in h or h.startswith("."):
        raise ValueError(f"host inválido para a tabela dominio: {host!r}")
    return h


class SqliteHealthStore:
    """``HealthStore`` da plataforma (D106). Uma instância por processo agendador (D107).

    ``agora`` dá o instante (epoch UTC) gravado em ``atualizado_em``; os testes o injetam.
    ``ao_abrir_disjuntor`` recebe o slug da fonte na transição de fechado para aberto (D124
    item 4). A conexão deve ser usada só pelo laço que roda o motor (D107 item 1).
    """

    estado_saude = ESTADO_SAUDE_SQLITE

    def __init__(
        self,
        conn: sqlite3.Connection,
        *,
        agora: Callable[[], float] | None = None,
        ao_abrir_disjuntor: Callable[[str], None] | None = None,
    ):
        self.conn = conn
        self._agora = agora if agora is not None else time.time
        self._ao_abrir = ao_abrir_disjuntor
        self._pisos: dict[str, float | None] = {}
        self._sondando: dict[str, bool] = {}
        self._travas: dict[str, asyncio.Lock] = {}
        self._requisicoes: dict[str, deque[float]] = {}
        self._robots: dict[str, RobotsEmCache] = {}

    # ------------------------------------------------------------ disjuntor (por fonte)

    def _fonte_id(self, fonte: str) -> int:
        linha = self.conn.execute("SELECT id FROM fonte WHERE slug = ?", (fonte,)).fetchone()
        if linha is None:
            raise LookupError(f"fonte {fonte!r} não está no catálogo")
        return int(linha[0])

    def disjuntor(self, fonte: str) -> EstadoDisjuntor:
        linha = self.conn.execute(
            "SELECT s.estado, s.falhas_json, s.aberturas, s.aberto_ate FROM fonte_saude s"
            " JOIN fonte f ON f.id = s.fonte_id WHERE f.slug = ?",
            (fonte,),
        ).fetchone()
        sondando = self._sondando.get(fonte, False)
        if linha is None:
            return EstadoDisjuntor(sondando=sondando)
        falhas = json.loads(linha["falhas_json"])
        return EstadoDisjuntor(
            estado=linha["estado"],
            falhas={str(k): int(v) for k, v in falhas.items()},
            aberturas=int(linha["aberturas"]),
            aberto_ate=epoch_de_iso(linha["aberto_ate"]) if linha["aberto_ate"] else None,
            sondando=sondando,
        )

    def salva_disjuntor(self, fonte: str, estado: EstadoDisjuntor) -> None:
        if estado.estado not in _ESTADOS:
            raise ValueError(f"estado do disjuntor inválido: {estado.estado!r}")
        self._sondando[fonte] = estado.sondando
        aberto_ate = iso_z_teto(estado.aberto_ate) if estado.aberto_ate is not None else None
        if estado.estado == "aberto" and aberto_ate is None:  # o CHECK da tabela
            raise ValueError("disjuntor aberto sem aberto_ate")
        fonte_id = self._fonte_id(fonte)
        abriu = False
        if estado.estado == "aberto" and self._ao_abrir is not None:
            anterior = self.conn.execute(
                "SELECT estado FROM fonte_saude WHERE fonte_id = ?", (fonte_id,)
            ).fetchone()
            abriu = anterior is None or anterior["estado"] == "fechado"
        self.conn.execute(
            "INSERT INTO fonte_saude (fonte_id, estado, falhas_json, aberturas, aberto_ate,"
            " atualizado_em) VALUES (?, ?, ?, ?, ?, ?)"
            " ON CONFLICT(fonte_id) DO UPDATE SET estado = excluded.estado,"
            " falhas_json = excluded.falhas_json, aberturas = excluded.aberturas,"
            " aberto_ate = excluded.aberto_ate, atualizado_em = excluded.atualizado_em",
            (
                fonte_id,
                estado.estado,
                json.dumps(dict(estado.falhas), sort_keys=True),
                max(0, int(estado.aberturas)),
                aberto_ate,
                iso_z_teto(self._agora()),
            ),
        )
        if abriu and self._ao_abrir is not None:
            try:
                self._ao_abrir(fonte)
            except Exception:  # o aviso nunca derruba a execução (D124 item 8)
                log.exception("aviso de disjuntor aberto da fonte %s falhou", fonte)

    # ------------------------------------------------------------ espaçamento (por domínio)

    def pacer(self, dominio: str) -> EstadoPacer:
        host = normaliza_host(dominio)
        linha = self.conn.execute(
            "SELECT multiplicador, proxima_em, sequencia_ok FROM dominio WHERE host = ?",
            (host,),
        ).fetchone()
        piso = self._pisos.get(host)
        if linha is None:
            return EstadoPacer(piso_s=piso)
        return EstadoPacer(
            multiplicador=float(linha["multiplicador"]),
            proxima_em=epoch_de_iso(linha["proxima_em"]) if linha["proxima_em"] else 0.0,
            sucessos_seguidos=int(linha["sequencia_ok"]),
            piso_s=piso,
        )

    def salva_pacer(self, dominio: str, estado: EstadoPacer) -> None:
        host = normaliza_host(dominio)
        self._pisos[host] = estado.piso_s
        proxima = iso_z_teto(estado.proxima_em) if estado.proxima_em > 0 else None
        self.conn.execute(
            "INSERT INTO dominio (host, multiplicador, proxima_em, sequencia_ok, atualizado_em)"
            " VALUES (?, ?, ?, ?, ?)"
            " ON CONFLICT(host) DO UPDATE SET multiplicador = excluded.multiplicador,"
            " proxima_em = excluded.proxima_em, sequencia_ok = excluded.sequencia_ok,"
            " atualizado_em = excluded.atualizado_em",
            (
                host,
                float(estado.multiplicador),
                proxima,
                max(0, int(estado.sucessos_seguidos)),
                iso_z_teto(self._agora()),
            ),
        )

    def trava(self, dominio: str) -> asyncio.Lock:
        return self._travas.setdefault(normaliza_host(dominio), asyncio.Lock())

    # ------------------------------------------------------------ requisições

    def registra_requisicao(self, fonte: str, dominio: str, em: float) -> None:
        """Orçamento por hora (D109 item 2): conta em memória, por domínio."""
        self._requisicoes.setdefault(normaliza_host(dominio), deque()).append(em)

    def requisicoes_desde(self, dominio: str, desde: float) -> int:
        fila = self._requisicoes.get(normaliza_host(dominio))
        if not fila:
            return 0
        while fila and fila[0] < desde:
            fila.popleft()
        return len(fila)

    def conclui_requisicao(self, fonte: str, requisicao: Requisicao) -> None:
        """Grava a linha de ``requisicao_log`` da tentativa que terminou (D109 item 4)."""
        if requisicao.tipo not in _TIPOS:
            raise ValueError(f"tipo de requisição desconhecido: {requisicao.tipo!r}")
        status = requisicao.status_http
        valores: tuple[Any, ...] = (
            iso_z_teto(requisicao.em),
            self._fonte_id(fonte),
            status if status is not None and 100 <= status <= 599 else None,
            requisicao.tipo,
            max(0, requisicao.duracao_ms) if requisicao.duracao_ms is not None else None,
            max(0, requisicao.bytes) if requisicao.bytes is not None else None,
            max(1, requisicao.tentativa),
            max(0.0, requisicao.espera_s),
            requisicao.multiplicador if requisicao.multiplicador > 0 else None,
        )
        self.conn.execute(
            "INSERT INTO requisicao_log (em, fonte_id, status_http, tipo, duracao_ms, bytes,"
            " tentativa, espera_s, multiplicador) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            valores,
        )

    # ------------------------------------------------------------ robots.txt (só memória)

    def robots(self, origem: str) -> RobotsEmCache | None:
        return self._robots.get(origem)

    def salva_robots(self, origem: str, robots: RobotsEmCache) -> None:
        self._robots[origem] = robots
