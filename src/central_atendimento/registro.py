"""Logs sem CPF nem e-mail."""

import logging

from central_atendimento.privacidade import ocultar_dados_pessoais


class FormatadorSemDadosPessoais(logging.Formatter):
    """Oculta no texto final, então vale também para argumentos e rastros de erro."""

    def __init__(self, original: logging.Formatter) -> None:
        super().__init__()
        self._original = original

    def format(self, record: logging.LogRecord) -> str:
        return ocultar_dados_pessoais(self._original.format(record))


def configurar_logs(nivel: str) -> None:
    raiz = logging.getLogger()
    if not raiz.handlers:
        logging.basicConfig(format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("central_atendimento").setLevel(nivel.upper())
    # O uvicorn tem saídas próprias, que não passam pela raiz.
    for nome in ("", "uvicorn", "uvicorn.access", "uvicorn.error"):
        for saida in logging.getLogger(nome).handlers:
            if not isinstance(saida.formatter, FormatadorSemDadosPessoais):
                saida.setFormatter(
                    FormatadorSemDadosPessoais(saida.formatter or logging.Formatter())
                )
