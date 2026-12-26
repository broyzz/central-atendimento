"""Escolha do modelo pela configuração."""

from central_atendimento.config import Settings
from central_atendimento.modelos.base import Modelo
from central_atendimento.modelos.precos import PRECOS, PREFIXO_SIMULADO
from central_atendimento.modelos.simulado import ModeloSimulado


class ConfiguracaoInvalida(Exception):
    pass


def criar_modelo(settings: Settings, nome: str) -> Modelo:
    if nome not in PRECOS:
        raise ConfiguracaoInvalida(f"Inclua o preço de {nome!r} em modelos/precos.py.")
    if settings.provedor == "simulado":
        return ModeloSimulado(
            f"{PREFIXO_SIMULADO}{nome}",
            settings.simulado_pausa_ms / 1000,
            settings.simulado_barato_fora_do_ar and nome == settings.modelo_barato,
        )
    chave = settings.gemini_api_key.get_secret_value()
    if not chave:
        raise ConfiguracaoInvalida(
            "Preencha GEMINI_API_KEY no .env ou use PROVEDOR=simulado para testar sem chave."
        )
    # Importado só aqui porque o SDK leva alguns segundos para carregar.
    from central_atendimento.modelos.gemini import ModeloGemini

    return ModeloGemini(chave, nome)
