from datetime import timedelta

from central_atendimento.banco import Pool, preencher
from central_atendimento.tempo import hoje


def test_preenche_clientes_pedidos_e_politicas(pool: Pool) -> None:
    with pool.connection() as conexao:
        contagens = conexao.execute(
            "SELECT (SELECT count(*) FROM clientes) AS clientes,"
            " (SELECT count(*) FROM pedidos) AS pedidos,"
            " (SELECT count(*) FROM politicas) AS politicas"
        ).fetchone()
    assert contagens == {"clientes": 4, "pedidos": 10, "politicas": 12}


def test_preencher_de_novo_nao_altera_nada(pool: Pool) -> None:
    assert preencher(pool) is False


def test_total_do_pedido_e_a_soma_dos_itens(pool: Pool) -> None:
    with pool.connection() as conexao:
        divergentes = conexao.execute(
            "SELECT p.id FROM pedidos p JOIN itens_pedido i ON i.pedido_id = p.id"
            " GROUP BY p.id HAVING p.total <> sum(i.preco * i.quantidade)"
        ).fetchall()
    assert divergentes == []


def test_datas_acompanham_o_dia_do_preenchimento(pool: Pool) -> None:
    with pool.connection() as conexao:
        pedido = conexao.execute("SELECT entregue_em FROM pedidos WHERE id = 1001").fetchone()
    assert pedido == {"entregue_em": hoje() - timedelta(days=3)}


def test_token_nao_fica_em_texto_no_banco(pool: Pool) -> None:
    with pool.connection() as conexao:
        linhas = conexao.execute("SELECT * FROM clientes").fetchall()
    assert "teste-ana" not in str(linhas)
