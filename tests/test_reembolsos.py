from concurrent.futures import ThreadPoolExecutor

import pytest

from central_atendimento.banco import Pool
from central_atendimento.reembolsos import DecisaoConflitante, Motivo, Reembolsos


def contar_estornos(pool: Pool) -> int:
    with pool.connection() as conexao:
        return len(conexao.execute("SELECT * FROM estornos").fetchall())


def test_preparar_deixa_pendente_e_nao_devolve_valor(pool: Pool) -> None:
    reembolso = Reembolsos(pool).preparar("ana", 1001, "arrependimento")
    assert reembolso["situacao"] == "pendente"
    assert reembolso["valor"] == "249.90"
    assert contar_estornos(pool) == 0


@pytest.mark.parametrize(
    ("cliente", "pedido", "motivo", "trecho"),
    [
        ("ana", 2001, "arrependimento", "não encontrado"),
        ("ana", 9999, "defeito", "não encontrado"),
        ("ana", 1002, "arrependimento", "enviado"),
        ("ana", 1003, "arrependimento", "7 dias"),
        ("carla", 3001, "defeito", "90 dias"),
        ("carla", 3002, "arrependimento", "cancelado"),
    ],
)
def test_regras_recusam_sem_criar_nada(
    pool: Pool, cliente: str, pedido: int, motivo: Motivo, trecho: str
) -> None:
    servico = Reembolsos(pool)
    assert trecho in servico.preparar(cliente, pedido, motivo)["erro"]
    assert servico.listar() == []


def test_defeito_tem_prazo_maior(pool: Pool) -> None:
    assert Reembolsos(pool).preparar("ana", 1003, "defeito")["situacao"] == "pendente"


def test_pedir_de_novo_devolve_o_mesmo(pool: Pool) -> None:
    servico = Reembolsos(pool)
    with ThreadPoolExecutor(5) as executor:
        futuros = [
            executor.submit(servico.preparar, "ana", 1001, "arrependimento") for _ in range(5)
        ]
        ids = {f.result()["reembolso"] for f in futuros}
    assert len(ids) == 1
    assert len(servico.listar()) == 1


def test_aprovacao_sobrevive_a_reinicio(pool: Pool) -> None:
    id = Reembolsos(pool).preparar("ana", 1001, "arrependimento")["reembolso"]
    depois_de_reiniciar = Reembolsos(pool)
    assert depois_de_reiniciar.decidir(id, "aprovar")["situacao"] == "aprovado"
    assert contar_estornos(pool) == 1


def test_queda_antes_de_iniciar_o_fluxo_nao_trava_a_decisao(pool: Pool) -> None:
    servico = Reembolsos(pool)
    id = servico.preparar("ana", 1001, "arrependimento")["reembolso"]
    with pool.connection() as conexao:
        conexao.execute("TRUNCATE checkpoints, checkpoint_blobs, checkpoint_writes")
    assert servico.decidir(id, "aprovar")["situacao"] == "aprovado"
    assert contar_estornos(pool) == 1


def test_aprovacoes_simultaneas_geram_um_estorno(pool: Pool) -> None:
    servico = Reembolsos(pool)
    id = servico.preparar("ana", 1001, "arrependimento")["reembolso"]
    with ThreadPoolExecutor(8) as executor:
        resultados = list(executor.map(lambda _: servico.decidir(id, "aprovar"), range(8)))
    assert {r["situacao"] for r in resultados} == {"aprovado"}
    assert contar_estornos(pool) == 1


def test_recusa_nao_gera_estorno_e_permite_novo_pedido(pool: Pool) -> None:
    servico = Reembolsos(pool)
    id = servico.preparar("ana", 1001, "arrependimento")["reembolso"]
    servico.decidir(id, "recusar", "produto sem acessórios")
    assert contar_estornos(pool) == 0
    with pytest.raises(DecisaoConflitante):
        servico.decidir(id, "aprovar")
    novo = servico.preparar("ana", 1001, "defeito")
    assert novo["reembolso"] != id


def test_observacao_interna_nao_chega_ao_cliente(pool: Pool) -> None:
    servico = Reembolsos(pool)
    id = servico.preparar("ana", 1001, "arrependimento")["reembolso"]
    servico.decidir(id, "recusar", "suspeita de fraude")
    assert "fraude" not in str(servico.do_cliente("ana"))
