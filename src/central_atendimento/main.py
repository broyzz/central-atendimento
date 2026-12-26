"""API da Central de Atendimento."""

import hmac
from collections.abc import AsyncIterator, Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from typing import Annotated, Any
from uuid import UUID

import redis
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field
from redis.backoff import NoBackoff
from redis.retry import Retry

from central_atendimento.acesso import Cliente, identificar_cliente
from central_atendimento.agente import INSTRUCOES
from central_atendimento.atendimento import Atendimento
from central_atendimento.banco import Pool, abrir_pool, criar_tabelas, preencher
from central_atendimento.cache import CacheDeRespostas
from central_atendimento.config import Settings, settings
from central_atendimento.memoria import ConversaDeOutroCliente, ConversaOcupada
from central_atendimento.privacidade import ocultar_dados_pessoais
from central_atendimento.rastreamento import ler_rastros
from central_atendimento.reembolsos import (
    Decisao,
    DecisaoConflitante,
    ReembolsoNaoEncontrado,
    Situacao,
)
from central_atendimento.registro import configurar_logs
from central_atendimento.roteador import Roteador, criar_roteador
from central_atendimento.transmissao import transmitir

Credencial = Annotated[HTTPAuthorizationCredentials, Depends(HTTPBearer())]


class NovaMensagem(BaseModel):
    texto: str = Field(min_length=1, max_length=2000)


class PedidoDeDecisao(BaseModel):
    decisao: Decisao
    observacao: str | None = Field(default=None, max_length=500)


def _exigir_atendente(request: Request, credencial: Credencial) -> None:
    esperado = request.app.state.settings.atendente_token.get_secret_value()
    if not esperado or not hmac.compare_digest(credencial.credentials.encode(), esperado.encode()):
        raise HTTPException(403, "Só atendentes podem fazer isso.")


def _criar_cache(settings: Settings, pool: Pool) -> CacheDeRespostas:
    # Com o Redis fora do ar, o atendimento segue sem cache e espera no máximo meio segundo.
    cliente = redis.Redis.from_url(
        settings.redis_url,
        decode_responses=True,
        socket_timeout=0.5,
        socket_connect_timeout=0.5,
        retry=Retry(NoBackoff(), 0),
    )
    versao = f"{INSTRUCOES}{settings.provedor}{settings.modelo_barato}{settings.modelo_forte}"
    return CacheDeRespostas(cliente, pool, versao)


def _atendimento(request: Request) -> Atendimento:
    atendimento: Atendimento = request.app.state.atendimento
    return atendimento


def _exigir_cliente(request: Request, credencial: Credencial) -> Cliente:
    cliente = identificar_cliente(request.app.state.pool, credencial.credentials)
    if cliente is None:
        raise HTTPException(401, "Token inválido.")
    return cliente


ServicoDeAtendimento = Annotated[Atendimento, Depends(_atendimento)]
ClienteIdentificado = Annotated[Cliente, Depends(_exigir_cliente)]


def criar_app(
    settings: Settings,
    esquema: str = "public",
    roteador: Callable[[Settings, Pool], Roteador] = criar_roteador,
) -> FastAPI:
    @asynccontextmanager
    async def ciclo_de_vida(app: FastAPI) -> AsyncIterator[None]:
        configurar_logs(settings.log_level)
        # Ao encerrar, espera as respostas em andamento antes de fechar o banco.
        with (
            abrir_pool(settings.database_url, esquema) as pool,
            ThreadPoolExecutor(settings.conversas_simultaneas) as executor,
        ):
            criar_tabelas(pool)
            preencher(pool)
            app.state.settings = settings
            app.state.pool = pool
            app.state.executor = executor
            app.state.atendimento = Atendimento(
                pool, roteador(settings, pool), _criar_cache(settings, pool)
            )
            yield

    app = FastAPI(title="Central de Atendimento", lifespan=ciclo_de_vida)

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/conversas/{id}/mensagens")
    def enviar_mensagem(
        id: UUID,
        mensagem: NovaMensagem,
        cliente: ClienteIdentificado,
        servico: ServicoDeAtendimento,
        request: Request,
    ) -> StreamingResponse:
        try:
            servico.memoria.ocupar(cliente.id, id)
        except ConversaDeOutroCliente as erro:
            raise HTTPException(404, "Conversa não encontrada.") from erro
        except ConversaOcupada as erro:
            raise HTTPException(409, "Aguarde o fim da resposta anterior.") from erro
        eventos = servico.atender(cliente, id, mensagem.texto)
        return StreamingResponse(
            transmitir(request.app.state.executor, eventos),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-store"},
        )

    @app.get("/conversas/{id}/rastreamento", dependencies=[Depends(_exigir_atendente)])
    def ver_rastreamento(id: UUID, request: Request) -> dict[str, Any]:
        return ler_rastros(request.app.state.pool, id)

    @app.delete("/clientes/{id}/memoria", status_code=204)
    def apagar_memoria(
        id: str, cliente: ClienteIdentificado, servico: ServicoDeAtendimento
    ) -> None:
        if id != cliente.id:
            raise HTTPException(403, "Você só pode apagar a sua própria memória.")
        try:
            servico.memoria.apagar(cliente.id)
        except ConversaOcupada as erro:
            raise HTTPException(409, "Aguarde o fim da resposta em andamento.") from erro

    @app.get("/reembolsos", dependencies=[Depends(_exigir_atendente)])
    def listar_reembolsos(
        servico: ServicoDeAtendimento, situacao: Situacao | None = None
    ) -> list[dict[str, Any]]:
        return servico.reembolsos.listar(situacao)

    @app.post("/reembolsos/{id}/decisao", dependencies=[Depends(_exigir_atendente)])
    def decidir_reembolso(
        id: int, pedido: PedidoDeDecisao, servico: ServicoDeAtendimento
    ) -> dict[str, Any]:
        observacao = pedido.observacao and ocultar_dados_pessoais(pedido.observacao)
        try:
            return servico.reembolsos.decidir(id, pedido.decisao, observacao)
        except ReembolsoNaoEncontrado as erro:
            raise HTTPException(404, str(erro)) from erro
        except DecisaoConflitante as erro:
            raise HTTPException(409, str(erro)) from erro

    return app


app = criar_app(settings)
