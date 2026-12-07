"""Relógio injetável do ``Guard``: hora em epoch UTC (segundos) e espera assíncrona.

Nos testes, um relógio falso avança o tempo em ``dormir`` sem esperar de verdade (S2, 9.1).
"""

from __future__ import annotations

import asyncio
import time
from datetime import UTC, datetime
from typing import Protocol


class Relogio(Protocol):
    """Fonte de tempo do espaçamento, do disjuntor e do orçamento."""

    def agora(self) -> float:
        """Segundos desde a época (UTC)."""
        ...

    async def dormir(self, segundos: float) -> None:
        """Espera ``segundos`` sem bloquear o loop."""
        ...


class RelogioSistema:
    """Relógio de parede do sistema (o estado atravessa execuções, S2 5.2)."""

    def agora(self) -> float:
        return time.time()

    async def dormir(self, segundos: float) -> None:
        await asyncio.sleep(max(0.0, segundos))


def iso_utc(epoch: float) -> str:
    """Epoch em ISO-8601 UTC com ``Z``, sem fração (formato das datas do projeto, D38)."""
    return datetime.fromtimestamp(epoch, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
