import pytest

from central_atendimento.privacidade import ocultar_dados_pessoais


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        ("Meu CPF é 111.222.333-00.", "Meu CPF é [CPF]."),
        ("cpf 52998224725", "cpf [CPF]"),
        ("escreva para ana.souza@exemplo.test", "escreva para [EMAIL]"),
        ("pedido 1001, protocolo 12345678901", "pedido 1001, protocolo 12345678901"),
    ],
)
def test_oculta_cpf_e_email(texto: str, esperado: str) -> None:
    assert ocultar_dados_pessoais(texto) == esperado
