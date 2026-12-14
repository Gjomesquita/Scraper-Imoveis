"""Logging padrão do engine com saída em JSON (uma linha por registro)."""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from typing import Any, TextIO


class JsonFormatter(logging.Formatter):
    """Formata cada registro como um objeto JSON."""

    def format(self, record: logging.LogRecord) -> str:
        dados: dict[str, Any] = {
            # D64: UTC com Z, como as demais datas do projeto (D38).
            "ts": datetime.fromtimestamp(record.created, UTC).strftime("%Y-%m-%dT%H:%M:%S.")
            + f"{int(record.msecs):03d}Z",
            "nivel": record.levelname,
            "logger": record.name,
            "mensagem": record.getMessage(),
        }
        if record.exc_info:
            dados["excecao"] = self.formatException(record.exc_info)
        return json.dumps(dados, ensure_ascii=False, separators=(",", ":"))


def configure_logging(
    level: int | str = logging.INFO, stream: TextIO | None = None
) -> logging.Logger:
    """Configura o logger ``scraper_engine`` com ``JsonFormatter`` (stderr por padrão)."""
    logger = logging.getLogger("scraper_engine")
    logger.setLevel(level)
    for h in list(logger.handlers):
        if getattr(h, "_scraper_engine", False):
            logger.removeHandler(h)
    handler = logging.StreamHandler(stream)
    handler.setFormatter(JsonFormatter())
    handler._scraper_engine = True  # type: ignore[attr-defined]
    logger.addHandler(handler)
    logger.propagate = False
    return logger
