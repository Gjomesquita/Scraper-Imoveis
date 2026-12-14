"""Notificações push (S10, D124): canal, Web Push, chaves VAPID, textos e o notificador."""

from scraper_platform.notificacoes.canal import (
    Inscricao,
    Notificacao,
    NotificationChannel,
    ResultadoEnvio,
    TipoNotificacao,
)
from scraper_platform.notificacoes.notificador import (
    Notificador,
    ResultadoEnvios,
    textos_da_vertical,
)
from scraper_platform.notificacoes.textos import (
    ARQUIVO_TEXTOS,
    TEXTOS_PADRAO,
    Plural,
    TextosError,
    TextosNotificacao,
    carregar_textos,
    formata_reais,
)
from scraper_platform.notificacoes.vapid import (
    chave_publica_vapid,
    confere_vapid,
    gerar_par_vapid,
)
from scraper_platform.notificacoes.webpush import WebPushChannel

__all__ = [
    "ARQUIVO_TEXTOS",
    "TEXTOS_PADRAO",
    "Inscricao",
    "Notificacao",
    "NotificationChannel",
    "Notificador",
    "Plural",
    "ResultadoEnvio",
    "ResultadoEnvios",
    "TextosError",
    "TextosNotificacao",
    "TipoNotificacao",
    "WebPushChannel",
    "carregar_textos",
    "chave_publica_vapid",
    "confere_vapid",
    "formata_reais",
    "gerar_par_vapid",
    "textos_da_vertical",
]
