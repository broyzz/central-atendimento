"""Configurações lidas do ambiente ou do arquivo .env."""

from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    log_level: str = "INFO"
    database_url: str = "postgresql://central:central@127.0.0.1:5446/central"
    redis_url: str = "redis://127.0.0.1:6386/0"

    # Quem aprova reembolsos usa este token. Vazio, ninguém aprova.
    atendente_token: SecretStr = SecretStr("")

    # "unico": um agente com todas as ferramentas. "multi": triagem e três especialistas.
    versao_agente: Literal["unico", "multi"] = "unico"

    # Pasta do projeto MCP Brasil. Preenchida, liga a consulta de CEP.
    mcp_brasil_dir: str = ""

    provedor: Literal["gemini", "simulado"] = "gemini"
    gemini_api_key: SecretStr = SecretStr("")
    modelo_barato: str = "gemini-3.5-flash-lite"
    modelo_forte: str = "gemini-helium"
    orcamento_diario_usd: float = Field(default=0.05, ge=0)  # por cliente
    simulado_pausa_ms: int = 0  # espera entre as palavras, para o streaming ficar visível
    simulado_barato_fora_do_ar: bool = False  # para ver o plano B funcionando

    conversas_simultaneas: int = 40


settings = Settings()
