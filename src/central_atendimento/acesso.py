"""Identificação do cliente pelo token. O texto da conversa nunca define quem é o cliente."""

from dataclasses import dataclass

from central_atendimento.banco import Pool, resumir_token


@dataclass(frozen=True)
class Cliente:
    id: str
    nome: str


def identificar_cliente(pool: Pool, token: str) -> Cliente | None:
    with pool.connection() as conexao:
        linha = conexao.execute(
            "SELECT id, nome FROM clientes WHERE token_sha256 = %s", [resumir_token(token)]
        ).fetchone()
    return Cliente(linha["id"], linha["nome"]) if linha else None
