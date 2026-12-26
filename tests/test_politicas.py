import pytest

from central_atendimento.banco import Pool
from central_atendimento.politicas import buscar_politicas


@pytest.mark.parametrize(
    ("pergunta", "esperada"),
    [
        ("Posso trocar por outra cor?", "troca"),
        ("QUAL O PRAZO PARA DEVOLUCAO?", "arrependimento"),
        ("O produto chegou quebrado", "defeito"),
        ("vocês parcelam no cartão?", "pagamento"),
        ("Quanto custa o frete?", "entrega"),
        ("como pego a segunda via da nota fiscal", "nota-fiscal"),
    ],
)
def test_a_primeira_politica_e_a_esperada(pool: Pool, pergunta: str, esperada: str) -> None:
    assert buscar_politicas(pool, pergunta)[0].id == esperada


@pytest.mark.parametrize(
    "pergunta", ["Qual a capital da França?", "Me conte uma piada", "??", "de"]
)
def test_assunto_sem_politica_nao_traz_nada(pool: Pool, pergunta: str) -> None:
    assert buscar_politicas(pool, pergunta) == []


@pytest.mark.parametrize("pergunta", ["troca' | !troca:*", "a & | ( ) \\ :A", "'; DROP TABLE x"])
def test_sintaxe_de_busca_na_pergunta_nao_quebra(pool: Pool, pergunta: str) -> None:
    buscar_politicas(pool, pergunta)
