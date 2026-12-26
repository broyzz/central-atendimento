"""Escolha do modelo pela configuração."""

from central_atendimento.config import Settings
from central_atendimento.modelos.base import Modelo
from central_atendimento.modelos.simulado import ModeloSimulado


class ConfiguracaoInvalida(Exception):
    pass


def criar_modelo(settings: Settings, nome: str) -> Modelo:
    if settings.provedor == "simulado":
        return ModeloSimulado(f"simulado:{nome}", settings.simulado_pausa_ms / 1000)
    chave = settings.gemini_api_key.get_secret_value()
    if not chave:
        raise ConfiguracaoInvalida(
            "Preencha GEMINI_API_KEY no .env ou use PROVEDOR=simulado para testar sem chave."
        )
    # Importado só aqui porque o SDK leva alguns segundos para carregar.
    from central_atendimento.modelos.gemini import ModeloGemini

    return ModeloGemini(chave, nome)
