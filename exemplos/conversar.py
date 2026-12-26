"""Conversa com a API pelo terminal, mostrando a resposta aos poucos.

Uso: uv run python exemplos/conversar.py [--cliente ana] [--conversa ID] ["mensagem" ...]

Sem mensagens, abre uma conversa interativa. Enter vazio encerra.
"""

import argparse
import json
import sys
from collections.abc import Iterable, Iterator
from uuid import uuid4

import httpx


def enviar(url: str, cliente: str, conversa: str, texto: str) -> None:
    evento = ""
    with httpx.stream(
        "POST",
        f"{url}/conversas/{conversa}/mensagens",
        json={"texto": texto},
        headers={"Authorization": f"Bearer teste-{cliente}"},
        timeout=120,
    ) as resposta:
        if resposta.status_code != 200:
            resposta.read()
            print(f"Erro {resposta.status_code}: {resposta.text}")
            return
        for linha in resposta.iter_lines():
            if linha.startswith("event: "):
                evento = linha.removeprefix("event: ")
            elif linha.startswith("data: "):
                mostrar(evento, json.loads(linha.removeprefix("data: ")))


def mostrar(evento: str, dados: dict[str, object]) -> None:
    if evento in ("texto", "erro"):
        print(dados["texto"], end="", flush=True)
    elif evento == "ferramenta":
        print(f"[usando {dados['nome']}]")
    elif evento == "descartar":
        print("\n[o modelo falhou; outro vai responder do começo]")
    elif evento == "fim":
        print(f"\n[fontes conferidas: {dados['fontes']}]" if dados["fontes"] else "")


def perguntar() -> Iterator[str]:
    while texto := input("\nVocê: ").strip():
        yield texto


def main() -> None:
    parser = argparse.ArgumentParser(description="Conversa com a Central de Atendimento")
    parser.add_argument("mensagens", nargs="*")
    parser.add_argument("--cliente", default="ana", choices=["ana", "bruno", "carla", "diego"])
    parser.add_argument("--conversa", default=str(uuid4()))
    parser.add_argument("--url", default="http://127.0.0.1:8006")
    argumentos = parser.parse_args()
    print(f"Conversa {argumentos.conversa}")
    mensagens: Iterable[str] = argumentos.mensagens or perguntar()
    try:
        for texto in mensagens:
            enviar(argumentos.url, argumentos.cliente, argumentos.conversa, texto)
    except httpx.ConnectError:
        sys.exit(f"A API não respondeu em {argumentos.url}. Inicie-a em outro terminal.")


if __name__ == "__main__":
    main()
