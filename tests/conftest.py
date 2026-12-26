"""Serviços usados pelos testes.

Com TEST_DATABASE_URL e TEST_REDIS_URL (GitHub Actions), usa PostgreSQL e Redis reais.
Sem elas, usa um PostgreSQL embutido e um Redis simulado, para dispensar o Docker.
Nunca usa o banco do .env, porque os testes apagam os dados.

Com `pytest -n`, cada processo usa o próprio esquema do PostgreSQL e o próprio banco do Redis.
"""

import os
import threading
from collections.abc import Iterator
from pathlib import Path

import pytest
from psycopg import sql

from central_atendimento.acesso import identificar_cliente
from central_atendimento.banco import Pool
from central_atendimento.ferramentas import Contexto
from central_atendimento.memoria import Memoria
from central_atendimento.reembolsos import Reembolsos

PASTA_POSTGRES = Path(__file__).parent.parent / ".pytest_cache" / "postgres"
TABELAS_FIXAS = ["clientes", "pedidos", "itens_pedido", "politicas", "checkpoint_migrations"]
PROCESSO = int(os.environ.get("PYTEST_XDIST_WORKER", "gw0").removeprefix("gw"))
ESQUEMA = f"testes_{PROCESSO}"


def _postgres_embutido() -> str:
    import pixeltable_pgserver

    PASTA_POSTGRES.parent.mkdir(exist_ok=True)
    return str(pixeltable_pgserver.get_server(PASTA_POSTGRES, cleanup_mode="stop").get_uri())


def _redis_simulado() -> str:
    from fakeredis import TcpFakeServer

    servidor = TcpFakeServer(("127.0.0.1", 0))
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    return f"redis://127.0.0.1:{servidor.server_address[1]}"


@pytest.fixture(scope="session")
def url_do_banco() -> str:
    return os.environ.get("TEST_DATABASE_URL") or _postgres_embutido()


@pytest.fixture(scope="session")
def url_do_redis() -> str:
    return f"{os.environ.get('TEST_REDIS_URL') or _redis_simulado()}/{PROCESSO}"


@pytest.fixture(scope="session")
def _pool_da_sessao(url_do_banco: str) -> Iterator[Pool]:
    from central_atendimento.banco import abrir_pool, preencher, recriar_esquema

    # São dados descartáveis: não vale esperar o disco a cada gravação.
    os.environ["PGOPTIONS"] = "-c synchronous_commit=off"
    with abrir_pool(url_do_banco, ESQUEMA) as pool:
        recriar_esquema(pool, ESQUEMA)
        preencher(pool)
        yield pool


@pytest.fixture
def pool(_pool_da_sessao: Pool) -> Pool:
    """Banco com a loja fictícia e sem nada do teste anterior.

    Clientes, pedidos e políticas são preenchidos uma vez só: nenhum teste pode alterá-los.
    """
    with _pool_da_sessao.connection() as conexao:
        linhas = conexao.execute(
            "SELECT tablename FROM pg_tables WHERE schemaname = %s AND tablename <> ALL(%s)"
            # `reembolsos` por último, porque outras tabelas apontam para ela.
            " ORDER BY tablename = 'reembolsos'",
            [ESQUEMA, TABELAS_FIXAS],
        ).fetchall()
        for linha in linhas:
            nome = sql.Identifier(linha["tablename"])
            conexao.execute(sql.SQL("DELETE FROM {}").format(nome))
    return _pool_da_sessao


@pytest.fixture
def contexto(pool: Pool) -> Contexto:
    """Ana é a cliente dos testes, salvo quando o teste disser outra pessoa."""
    cliente = identificar_cliente(pool, "teste-ana")
    assert cliente is not None
    return Contexto(pool, cliente, Reembolsos(pool), Memoria(pool))
