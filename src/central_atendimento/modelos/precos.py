"""Custo das chamadas.

USD por 1 milhão de tokens (entrada, saída), nível pago "Standard". O raciocínio conta como saída.
Fonte: https://ai.google.dev/gemini-api/docs/pricing, consultada em 2026-12-26.
"""

PRECOS: dict[str, tuple[float, float]] = {
    "gemini-3.5-flash-lite": (0.30, 2.50),
    "gemini-helium": (1.50, 7.50),
}


PREFIXO_SIMULADO = "simulado:"


def calcular_custo(modelo: str, tokens_entrada: int, tokens_saida: int) -> float:
    """No simulado, é quanto o modelo imitado custaria. Nada é cobrado."""
    entrada, saida = PRECOS[modelo.removeprefix(PREFIXO_SIMULADO)]
    return (tokens_entrada * entrada + tokens_saida * saida) / 1_000_000
