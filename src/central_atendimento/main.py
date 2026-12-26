"""API da Central de Atendimento."""

import hmac
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated, Any

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field

from central_atendimento.banco import abrir_pool, criar_tabelas, preencher
from central_atendimento.config import Settings, settings
from central_atendimento.privacidade import ocultar_dados_pessoais
from central_atendimento.reembolsos import (
    Decisao,
    DecisaoConflitante,
    ReembolsoNaoEncontrado,
    Reembolsos,
    Situacao,
)

Credencial = Annotated[HTTPAuthorizationCredentials, Depends(HTTPBearer())]


class PedidoDeDecisao(BaseModel):
    decisao: Decisao
    observacao: str | None = Field(default=None, max_length=500)


def _exigir_atendente(request: Request, credencial: Credencial) -> None:
    esperado = request.app.state.settings.atendente_token.get_secret_value()
    if not esperado or not hmac.compare_digest(credencial.credentials.encode(), esperado.encode()):
        raise HTTPException(403, "Só atendentes podem fazer isso.")


def _reembolsos(request: Request) -> Reembolsos:
    servico: Reembolsos = request.app.state.reembolsos
    return servico


ServicoDeReembolsos = Annotated[Reembolsos, Depends(_reembolsos)]


def criar_app(settings: Settings, esquema: str = "public") -> FastAPI:
    @asynccontextmanager
    async def ciclo_de_vida(app: FastAPI) -> AsyncIterator[None]:
        with abrir_pool(settings.database_url, esquema) as pool:
            criar_tabelas(pool)
            preencher(pool)
            app.state.settings = settings
            app.state.reembolsos = Reembolsos(pool)
            yield

    app = FastAPI(title="Central de Atendimento", lifespan=ciclo_de_vida)

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/reembolsos", dependencies=[Depends(_exigir_atendente)])
    def listar_reembolsos(
        servico: ServicoDeReembolsos, situacao: Situacao | None = None
    ) -> list[dict[str, Any]]:
        return servico.listar(situacao)

    @app.post("/reembolsos/{id}/decisao", dependencies=[Depends(_exigir_atendente)])
    def decidir_reembolso(
        id: int, pedido: PedidoDeDecisao, servico: ServicoDeReembolsos
    ) -> dict[str, Any]:
        observacao = pedido.observacao and ocultar_dados_pessoais(pedido.observacao)
        try:
            return servico.decidir(id, pedido.decisao, observacao)
        except ReembolsoNaoEncontrado as erro:
            raise HTTPException(404, str(erro)) from erro
        except DecisaoConflitante as erro:
            raise HTTPException(409, str(erro)) from erro

    return app


app = criar_app(settings)
