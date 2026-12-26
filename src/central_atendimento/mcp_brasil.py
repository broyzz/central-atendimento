"""Ferramenta opcional: endereço de um CEP, pelo servidor MCP do projeto MCP Brasil.

Só é ligada com MCP_BRASIL_DIR no .env e exige `uv sync --extra mcp`. O servidor roda em outro
processo e consulta a BrasilAPI pela internet.
"""

import asyncio
import json
import logging
from typing import Any

from pydantic import Field

from central_atendimento.ferramentas import Argumentos, Contexto, Ferramenta, Resultado

log = logging.getLogger(__name__)

TEMPO_LIMITE_EM_SEGUNDOS = 20
INDISPONIVEL = "A consulta de CEP está indisponível agora."


class Cep(Argumentos):
    cep: str = Field(pattern=r"^\d{5}-?\d{3}$", description="CEP com 8 números, como 01001-000")


def criar_consulta_de_cep(pasta: str) -> Ferramenta:
    comando = ["uv", "run", "--directory", pasta, "python", "-m", "mcp_brasil.main"]
    return ferramenta_de_cep(comando)


def ferramenta_de_cep(comando: list[str]) -> Ferramenta:
    def consultar(_: Contexto, argumentos: Cep) -> Resultado:
        try:
            chamada = _chamar(comando, "consultar_cep", argumentos.model_dump())
            return asyncio.run(asyncio.wait_for(chamada, TEMPO_LIMITE_EM_SEGUNDOS))
        except Exception:  # processo, rede ou protocolo: nada disso pode derrubar a conversa
            log.warning("Falha ao consultar o MCP Brasil", exc_info=True)
            return {"erro": INDISPONIVEL}

    return Ferramenta(
        "consultar_cep",
        "Mostra a cidade e o estado de um CEP. Use para saber qual prazo de entrega vale.",
        Cep,
        consultar,
    )


async def _chamar(comando: list[str], nome: str, argumentos: dict[str, Any]) -> Resultado:
    from mcp import Client, StdioServerParameters

    servidor = StdioServerParameters(command=comando[0], args=comando[1:])
    async with Client(servidor, read_timeout_seconds=TEMPO_LIMITE_EM_SEGUNDOS) as cliente:
        resposta = await cliente.call_tool(nome, argumentos)
    texto = "".join(getattr(parte, "text", "") for parte in resposta.content)
    if resposta.is_error:
        return {"erro": texto or INDISPONIVEL}
    dados = resposta.structured_content or json.loads(texto)
    return {"endereco": dados}
