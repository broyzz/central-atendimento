"""Modelos falsos, com comportamento definido por cada teste."""

from collections.abc import Iterable, Iterator, Sequence
from typing import Any

from central_atendimento.ferramentas import Ferramenta
from central_atendimento.modelos.base import Chamada, FalhaDoModelo, Mensagem, Resposta

NOME = "simulado:gemini-3.5-flash-lite"


class ModeloRoteirizado:
    """Responde cada passo com o item seguinte do roteiro: um texto ou uma lista de chamadas."""

    def __init__(
        self, roteiro: Iterable[str | list[tuple[str, dict[str, Any]]]], nome: str = NOME
    ) -> None:
        self.nome = nome
        self.recebidas: list[list[Mensagem]] = []
        self.instrucoes: list[str] = []
        self._roteiro = iter(roteiro)

    def responder(
        self,
        instrucoes: str,
        mensagens: Sequence[Mensagem],
        ferramentas: Sequence[Ferramenta],
    ) -> Iterator[str | Resposta]:
        self.recebidas.append(list(mensagens))
        self.instrucoes.append(instrucoes)
        item = next(self._roteiro)
        if isinstance(item, str):
            yield item
            yield Resposta(item, [], 100, 20)
        else:
            chamadas = [Chamada(id=f"c{i}", nome=n, argumentos=a) for i, (n, a) in enumerate(item)]
            yield Resposta("", chamadas, 100, 20)


class ModeloForaDoAr:
    def __init__(self, nome: str = NOME, antes_de_falhar: str = "") -> None:
        self.nome = nome
        self.chamadas = 0
        self._antes = antes_de_falhar

    def responder(
        self,
        instrucoes: str,
        mensagens: Sequence[Mensagem],
        ferramentas: Sequence[Ferramenta],
    ) -> Iterator[str | Resposta]:
        self.chamadas += 1
        if self._antes:
            yield self._antes
        raise FalhaDoModelo("indisponível")


def repetir_para_sempre(item: Any) -> Iterator[Any]:
    while True:
        yield item
