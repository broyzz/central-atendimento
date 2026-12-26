"""Conexão com o PostgreSQL, criação das tabelas e dados fictícios da loja.

Uso: uv run python -m central_atendimento.banco [--recriar]
"""

import argparse
import hashlib
import json
from datetime import timedelta
from decimal import Decimal
from importlib.resources import files
from typing import Any

from langgraph.checkpoint.postgres import PostgresSaver
from psycopg import Connection, sql
from psycopg.rows import DictRow, dict_row
from psycopg_pool import ConnectionPool

from central_atendimento.config import settings
from central_atendimento.politicas import gravar_politica
from central_atendimento.tempo import hoje

Pool = ConnectionPool[Connection[DictRow]]

_PACOTE = files("central_atendimento")
# Número qualquer, só para dois processos não criarem as tabelas ao mesmo tempo.
_TRAVA_DE_CRIACAO = 5446


def abrir_pool(url: str, esquema: str = "public", maximo: int = 10) -> Pool:
    """Abre o pool. O `esquema` separa, no mesmo banco, a loja das execuções de avaliação."""

    def preparar(conexao: Connection[DictRow]) -> None:
        conexao.execute(sql.SQL("SET search_path TO {}").format(sql.Identifier(esquema)))

    # autocommit: cada comando vale sozinho. Quem precisa de mais de um usa conexao.transaction().
    return ConnectionPool(
        url,
        min_size=1,
        max_size=maximo,
        kwargs={"autocommit": True, "row_factory": dict_row},
        configure=preparar,
        open=True,
    )


def criar_tabelas(pool: Pool) -> None:
    comandos = _PACOTE.joinpath("esquema.sql").read_text(encoding="utf-8")
    with pool.connection() as conexao, conexao.transaction():
        conexao.execute("SELECT pg_advisory_xact_lock(%s)", [_TRAVA_DE_CRIACAO])
        conexao.execute(comandos)
    PostgresSaver(pool).setup()  # tabelas dos checkpoints do LangGraph


def recriar_esquema(pool: Pool, esquema: str) -> None:
    """Apaga tudo do esquema e recria as tabelas vazias."""
    nome = sql.Identifier(esquema)
    with pool.connection() as conexao, conexao.transaction():
        conexao.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(nome))
        conexao.execute(sql.SQL("CREATE SCHEMA {}").format(nome))
    criar_tabelas(pool)


def _ler_dados(arquivo: str) -> Any:
    return json.loads(_PACOTE.joinpath("dados", arquivo).read_text(encoding="utf-8"))


def resumir_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def preencher(pool: Pool) -> bool:
    """Grava a loja fictícia se o banco estiver vazio. Devolve se gravou."""
    loja = _ler_dados("loja.json")
    with pool.connection() as conexao, conexao.transaction():
        conexao.execute("SELECT pg_advisory_xact_lock(%s)", [_TRAVA_DE_CRIACAO])
        if conexao.execute("SELECT 1 FROM clientes LIMIT 1").fetchone():
            return False
        for c in loja["clientes"]:
            conexao.execute(
                "INSERT INTO clientes (id, nome, email, cpf, token_sha256)"
                " VALUES (%s, %s, %s, %s, %s)",
                [c["id"], c["nome"], c["email"], c["cpf"], resumir_token(c["token"])],
            )
        for p in loja["pedidos"]:
            entregue_ha = p.get("entregue_ha")
            conexao.execute(
                "INSERT INTO pedidos"
                " (id, cliente_id, situacao, comprado_em, entregue_em, rastreio, total)"
                " VALUES (%s, %s, %s, %s, %s, %s, %s)",
                [
                    p["id"],
                    p["cliente"],
                    p["situacao"],
                    hoje() - timedelta(days=p["comprado_ha"]),
                    None if entregue_ha is None else hoje() - timedelta(days=entregue_ha),
                    p.get("rastreio"),
                    sum(Decimal(i["preco"]) * i["quantidade"] for i in p["itens"]),
                ],
            )
            for i in p["itens"]:
                conexao.execute(
                    "INSERT INTO itens_pedido (pedido_id, produto, quantidade, preco)"
                    " VALUES (%s, %s, %s, %s)",
                    [p["id"], i["produto"], i["quantidade"], i["preco"]],
                )
        for politica in _ler_dados("politicas.json"):
            gravar_politica(conexao, **politica)
    return True


def main() -> None:
    parser = argparse.ArgumentParser(description="Cria e preenche o banco fictício")
    parser.add_argument(
        "--recriar", action="store_true", help="apaga todos os dados antes e atualiza as datas"
    )
    recriar = parser.parse_args().recriar
    with abrir_pool(settings.database_url) as pool:
        if recriar:
            recriar_esquema(pool, "public")
        else:
            criar_tabelas(pool)
        gravou = preencher(pool)
    print("Banco preenchido." if gravou else "O banco já tinha dados. Nada foi alterado.")


if __name__ == "__main__":
    main()
