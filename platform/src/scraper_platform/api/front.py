"""Front compilado servido pela própria API, na mesma origem (D125 item 1).

Com ``IMOVEIS_WEB_DIR`` (``Config.web_dir``) apontando para a pasta do ``npm run build``, a API
monta a pasta em ``/`` depois das rotas: as rotas da API casam primeiro, e o resto vai para os
arquivos. Os arquivos do front são abertos (sem token): o caminho de cada arquivo que existe na
pasta na subida entra na lista de abertos do ``ExigeToken``, por igualdade exata, e qualquer
outro caminho segue pedindo o token (D112 item 3). Não há volta para o ``index.html`` em
caminho desconhecido: o app tem uma página só (``/``), com o estado na query string.
"""

from __future__ import annotations

from pathlib import Path

from starlette.responses import Response
from starlette.staticfiles import StaticFiles
from starlette.types import Scope

#: Pasta dos arquivos com hash no nome (``vite build``); só estes podem ficar em cache.
PASTA_COM_HASH = "assets/"


def caminhos_do_front(pasta: Path) -> frozenset[str]:
    """Caminhos de URL abertos: ``/`` e cada arquivo da pasta (``/sw.js``, ``/assets/...``)."""
    arquivos = {"/" + p.relative_to(pasta).as_posix() for p in pasta.rglob("*") if p.is_file()}
    return frozenset(arquivos | {"/"})


class FrontEstatico(StaticFiles):
    """``StaticFiles`` em modo HTML; fora de ``assets/`` (``index.html``, ``sw.js``,
    ``config.json``, manifesto), ``Cache-Control: no-cache`` para o navegador conferir a versão
    a cada visita e não juntar um ``index.html`` velho com os arquivos de outra imagem."""

    def __init__(self, pasta: Path) -> None:
        super().__init__(directory=pasta, html=True)

    async def get_response(self, path: str, scope: Scope) -> Response:
        resposta = await super().get_response(path, scope)
        if not path.replace("\\", "/").startswith(PASTA_COM_HASH):
            resposta.headers["Cache-Control"] = "no-cache"
        return resposta
