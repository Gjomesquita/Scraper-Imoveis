"""Canal Web Push (D124 item 1) com ``pywebpush`` e ``py-vapid`` (MPL-2.0, D25).

``enviar`` cifra o JSON da notificação para a inscrição e o entrega ao serviço de push do
navegador, assinado com a chave VAPID. É síncrono (``requests``): o ``Notificador`` o chama
numa thread. Nenhum erro escapa: resposta acima de 202 vira ``ResultadoEnvio`` com o status
(404 e 410 marcam a inscrição como morta); erro de rede ou de cifra, ``ResultadoEnvio`` sem
status.
"""

from __future__ import annotations

import json
import logging
from typing import Any

from pywebpush import WebPushException, webpush  # type: ignore[import-untyped]

from scraper_platform.notificacoes.canal import Inscricao, Notificacao, ResultadoEnvio
from scraper_platform.notificacoes.vapid import carregar_vapid

log = logging.getLogger("scraper_platform.notificacoes")

#: Quanto tempo o serviço de push guarda a mensagem se o aparelho estiver fora do ar.
TTL_S = 24 * 60 * 60
#: Teto de cada pedido ao serviço de push.
TIMEOUT_S = 10.0


class WebPushChannel:
    """``NotificationChannel`` do Web Push.

    ``sessao`` é passada ao ``pywebpush`` como ``requests_session`` (os testes passam uma falsa,
    sem rede); sem ela, o ``pywebpush`` usa o ``requests``.
    """

    def __init__(
        self,
        chave_privada: str,
        assunto: str,
        *,
        ttl_s: int = TTL_S,
        timeout_s: float = TIMEOUT_S,
        sessao: Any = None,
    ) -> None:
        self._vapid = carregar_vapid(chave_privada)
        self._assunto = assunto
        self.ttl_s = ttl_s
        self.timeout_s = timeout_s
        self._sessao = sessao

    def enviar(self, inscricao: Inscricao, notificacao: Notificacao) -> ResultadoEnvio:
        try:
            resposta = webpush(
                subscription_info={
                    "endpoint": inscricao.endpoint,
                    "keys": {"p256dh": inscricao.chave_p256dh, "auth": inscricao.chave_auth},
                },
                data=json.dumps(notificacao.como_dict(), ensure_ascii=False),
                vapid_private_key=self._vapid,
                # O pywebpush acrescenta `aud` e `exp` ao dicionário: um novo por envio.
                vapid_claims={"sub": self._assunto},
                ttl=self.ttl_s,
                timeout=self.timeout_s,
                requests_session=self._sessao,
            )
        except WebPushException as exc:
            status = exc.status_code
            return ResultadoEnvio(ok=False, status_http=status, erro=_resumo(exc.message))
        except Exception as exc:  # rede, chave da inscrição inválida, cifra
            return ResultadoEnvio(ok=False, erro=_resumo(f"{type(exc).__name__}: {exc}"))
        return ResultadoEnvio(ok=True, status_http=getattr(resposta, "status_code", None))


def _resumo(texto: object) -> str:
    return str(texto).splitlines()[0][:200] if str(texto) else ""
