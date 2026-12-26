import sys
from pathlib import Path

import pytest

from central_atendimento.ferramentas import Contexto, executar_ferramenta
from central_atendimento.mcp_brasil import INDISPONIVEL, ferramenta_de_cep
from central_atendimento.perfis import montar_equipe

SERVIDOR = [sys.executable, str(Path(__file__).parent / "servidor_mcp_de_teste.py")]


@pytest.mark.parametrize(
    ("comando", "cep", "trecho"),
    [
        (SERVIDOR, "01001-000", "São Paulo"),
        (SERVIDOR, "00000-000", "CEP não encontrado"),
        (SERVIDOR, "abc", "Argumentos inválidos"),
        ([sys.executable, "-c", "raise SystemExit(1)"], "01001-000", INDISPONIVEL),
        (["programa-que-nao-existe"], "01001-000", INDISPONIVEL),
    ],
    ids=["encontrado", "inexistente", "invalido", "servidor caiu", "sem servidor"],
)
def test_consulta_de_cep(contexto: Contexto, comando: list[str], cep: str, trecho: str) -> None:
    ferramenta = ferramenta_de_cep(comando)
    resultado = executar_ferramenta((ferramenta,), contexto, "consultar_cep", {"cep": cep})
    assert trecho in str(resultado)


def test_so_entra_na_equipe_quando_configurada() -> None:
    assert "consultar_cep" not in montar_equipe("unico").ferramentas
    com_cep = montar_equipe("multi", (ferramenta_de_cep(SERVIDOR),))
    assert "consultar_cep" in {f.nome for f in com_cep.perfis["politicas"].ferramentas}
