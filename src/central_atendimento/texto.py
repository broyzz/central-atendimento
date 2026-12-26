"""Tratamento de texto compartilhado pela busca, pelo cache e pelo modelo simulado."""

import unicodedata


def normalizar(texto: str) -> str:
    """Minúsculas e sem acentos."""
    decomposto = unicodedata.normalize("NFKD", texto.lower())
    return "".join(letra for letra in decomposto if not unicodedata.combining(letra))
