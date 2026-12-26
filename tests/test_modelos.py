import pytest

from central_atendimento.config import Settings
from central_atendimento.modelos import ConfiguracaoInvalida, criar_modelo


def test_simulado_dispensa_a_chave() -> None:
    settings = Settings(_env_file=None, provedor="simulado")  # type: ignore[call-arg]
    assert criar_modelo(settings, "x").nome == "simulado:x"


def test_gemini_sem_chave_explica_o_que_fazer() -> None:
    settings = Settings(_env_file=None, provedor="gemini", gemini_api_key="")  # type: ignore
    with pytest.raises(ConfiguracaoInvalida, match="GEMINI_API_KEY"):
        criar_modelo(settings, "x")
