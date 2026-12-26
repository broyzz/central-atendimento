"""Servidor MCP mínimo, no lugar do MCP Brasil. Não usa a internet."""

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

servidor = MCPServer("teste")


@servidor.tool()
def consultar_cep(cep: str) -> dict[str, str]:
    if cep == "00000-000":
        raise ToolError("CEP não encontrado.")
    return {"cep": cep, "cidade": "São Paulo", "estado": "SP"}


if __name__ == "__main__":
    servidor.run()
