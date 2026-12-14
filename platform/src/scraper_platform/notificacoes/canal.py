"""Interface de canal de notificação (D124 item 1) e o que passa por ela.

O canal recebe uma ``Notificacao`` e uma ``Inscricao`` e devolve um ``ResultadoEnvio``; quem
decide o que fazer com o resultado (desativar, somar falha, zerar) é o ``Notificador``
(D124 item 8). O envio é **síncrono** e bloqueante: o ``Notificador`` o chama numa thread
(``asyncio.to_thread``), fora do laço de eventos. Hoje só existe o Web Push
(``WebPushChannel``); outro canal é decisão nova.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal, Protocol

#: Valores de ``data.type`` no conteúdo da notificação (contrato da D124).
TipoNotificacao = Literal["novidades", "fonte_bloqueada", "teste"]


@dataclass(frozen=True)
class Notificacao:
    """O conteúdo de uma notificação; ``como_dict`` dá o JSON do contrato da D124."""

    titulo: str
    corpo: str
    tag: str
    url: str
    tipo: TipoNotificacao

    def como_dict(self) -> dict[str, Any]:
        return {
            "title": self.titulo,
            "body": self.corpo,
            "tag": self.tag,
            "data": {"url": self.url, "type": self.tipo},
        }


@dataclass(frozen=True)
class Inscricao:
    """Um dispositivo inscrito (``push_assinatura``, dicionário 4.9)."""

    endpoint: str
    chave_p256dh: str
    chave_auth: str


@dataclass(frozen=True)
class ResultadoEnvio:
    """Desfecho de um envio. ``status_http`` é o do serviço de push, quando houve resposta."""

    ok: bool
    status_http: int | None = None
    erro: str | None = None

    @property
    def inscricao_morta(self) -> bool:
        """404 ou 410: o serviço de push diz que a inscrição não existe mais (D124 item 8)."""
        return not self.ok and self.status_http in (404, 410)


class NotificationChannel(Protocol):
    """Canal de envio. Síncrono: o ``Notificador`` o chama fora do laço de eventos."""

    def enviar(self, inscricao: Inscricao, notificacao: Notificacao) -> ResultadoEnvio: ...
