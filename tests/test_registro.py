import io
import logging

from central_atendimento.registro import FormatadorSemDadosPessoais


def test_log_oculta_mensagem_argumentos_e_erro() -> None:
    saida = io.StringIO()
    manipulador = logging.StreamHandler(saida)
    manipulador.setFormatter(FormatadorSemDadosPessoais(logging.Formatter("%(message)s")))
    log = logging.Logger("teste")
    log.addHandler(manipulador)
    try:
        raise ValueError("cliente ana@exemplo.test")
    except ValueError:
        log.exception("Falha com o CPF %s", "111.222.333-00")
    texto = saida.getvalue()
    assert "[CPF]" in texto and "[EMAIL]" in texto
    assert "111.222" not in texto and "ana@" not in texto
