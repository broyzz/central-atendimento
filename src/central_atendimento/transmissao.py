"""Streaming no formato Server-Sent Events."""

import asyncio
import json
import logging
from collections.abc import AsyncIterator, Iterable, Iterator
from concurrent.futures import Executor
from typing import Any

log = logging.getLogger(__name__)


def formatar_evento(evento: dict[str, Any]) -> str:
    dados = {chave: valor for chave, valor in evento.items() if chave != "tipo"}
    return f"event: {evento['tipo']}\ndata: {json.dumps(dados, ensure_ascii=False)}\n\n"


def juntar_texto(eventos: Iterable[dict[str, Any]]) -> str:
    """O texto que vale. `descartar` anula o que veio antes de uma troca de modelo."""
    partes: list[str] = []
    for evento in eventos:
        if evento["tipo"] == "texto":
            partes.append(evento["texto"])
        elif evento["tipo"] == "descartar":
            partes.clear()
    return "".join(partes)


async def transmitir(executor: Executor, eventos: Iterator[dict[str, Any]]) -> AsyncIterator[str]:
    """Roda o atendimento em outra thread e repassa cada evento assim que ele surge.

    Se o cliente desconectar, o atendimento termina mesmo assim e a conversa fica completa.
    """
    fila: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue()
    ciclo = asyncio.get_running_loop()

    def produzir() -> None:
        try:
            for evento in eventos:
                ciclo.call_soon_threadsafe(fila.put_nowait, evento)
        except Exception:
            log.exception("O atendimento falhou")
            texto = "Não consegui concluir. Tente de novo em instantes."
            ciclo.call_soon_threadsafe(fila.put_nowait, {"tipo": "erro", "texto": texto})
        finally:
            ciclo.call_soon_threadsafe(fila.put_nowait, None)

    executor.submit(produzir)
    while (evento := await fila.get()) is not None:
        yield formatar_evento(evento)
