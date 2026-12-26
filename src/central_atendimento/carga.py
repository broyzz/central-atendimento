"""Teste de carga: várias conversas ao mesmo tempo contra a API em execução.

Uso: uv run python -m central_atendimento.carga [--conversas 20] [--url http://127.0.0.1:8006]

Use com PROVEDOR=simulado. Com o Gemini, cada conversa gera chamadas reais.
"""

import argparse
import asyncio
import json
import statistics
import sys
import time
from dataclasses import dataclass
from uuid import uuid4

import httpx

# Perguntas que não vêm do cache: cada conversa passa pelo modelo e pelo banco.
PERGUNTAS = [
    ("teste-ana", "Como está o pedido 1002?", "LJ1002BR"),
    ("teste-bruno", "Como está o pedido 2001?", "Notebook"),
    ("teste-carla", "Como está o pedido 3003?", "Caixa de Som"),
    ("teste-diego", "Como está o pedido 4002?", "LJ4002BR"),
]


@dataclass(frozen=True)
class Medida:
    primeiro_trecho: float
    total: float
    correta: bool


async def conversar(cliente: httpx.AsyncClient, numero: int) -> Medida:
    token, pergunta, esperado = PERGUNTAS[numero % len(PERGUNTAS)]
    inicio = time.perf_counter()
    primeiro = 0.0
    texto = evento = ""
    async with cliente.stream(
        "POST",
        f"/conversas/{uuid4()}/mensagens",
        json={"texto": pergunta},
        headers={"Authorization": f"Bearer {token}"},
    ) as resposta:
        async for linha in resposta.aiter_lines():
            if linha.startswith("event: "):
                evento = linha.removeprefix("event: ")
            elif linha.startswith("data: ") and evento == "texto":
                primeiro = primeiro or time.perf_counter() - inicio
                texto += json.loads(linha.removeprefix("data: "))["texto"]
    correta = resposta.status_code == 200 and evento == "fim" and esperado in texto
    return Medida(primeiro, time.perf_counter() - inicio, correta)


async def medir(url: str, conversas: int) -> list[Medida]:
    limites = httpx.Limits(max_connections=conversas)
    async with httpx.AsyncClient(base_url=url, timeout=60, limits=limites) as cliente:
        await cliente.get("/health")
        return await asyncio.gather(*(conversar(cliente, n) for n in range(conversas)))


def mostrar(medidas: list[Medida], duracao: float) -> None:
    primeiros = sorted(m.primeiro_trecho * 1000 for m in medidas)
    totais = sorted(m.total * 1000 for m in medidas)
    corretas = sum(m.correta for m in medidas)
    print(f"{len(medidas)} conversas ao mesmo tempo, {corretas} corretas, em {duracao:.2f} s")
    for nome, valores in (("Primeiro trecho", primeiros), ("Resposta completa", totais)):
        print(f"  {nome}: mediana {statistics.median(valores):.0f} ms, pior {valores[-1]:.0f} ms")


def main() -> None:
    parser = argparse.ArgumentParser(description="Mede a API com conversas simultâneas")
    parser.add_argument("--conversas", type=int, default=20)
    parser.add_argument("--url", default="http://127.0.0.1:8006")
    argumentos = parser.parse_args()
    falhou = False
    # Uma conversa sozinha serve de ponto de comparação.
    for quantidade in (1, argumentos.conversas):
        inicio = time.perf_counter()
        medidas = asyncio.run(medir(argumentos.url, quantidade))
        mostrar(medidas, time.perf_counter() - inicio)
        falhou = falhou or not all(m.correta for m in medidas)
    sys.exit(1 if falhou else 0)


if __name__ == "__main__":
    main()
