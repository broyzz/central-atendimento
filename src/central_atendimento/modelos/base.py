"""O que o agente espera de qualquer modelo, real ou simulado."""

from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal, NotRequired, Protocol, TypedDict

from central_atendimento.ferramentas import Ferramenta

MAXIMO_DE_TOKENS_DE_SAIDA = 2048


class Chamada(TypedDict):
    """Pedido do modelo para usar uma ferramenta."""

    id: str
    nome: str
    argumentos: dict[str, Any]


class Mensagem(TypedDict):
    """Item da conversa. É um dicionário simples para poder ser gravado nos checkpoints."""

    papel: Literal["cliente", "agente", "ferramenta"]
    texto: str
    chamadas: NotRequired[list[Chamada]]  # só do agente
    chamada_id: NotRequired[str]  # só da ferramenta
    nome: NotRequired[str]  # só da ferramenta
    modelo: NotRequired[str]  # só do agente: quem gerou
    passos_originais: NotRequired[list[dict[str, Any]]]  # só do agente: formato do provedor
    chamada_invalida: NotRequired[bool]  # só da ferramenta: o modelo errou o nome ou os argumentos


@dataclass(frozen=True)
class Resposta:
    texto: str
    chamadas: list[Chamada] = field(default_factory=list)
    tokens_entrada: int = 0
    tokens_saida: int = 0
    passos_originais: list[dict[str, Any]] = field(default_factory=list)
    modelo: str = ""  # preenchido pelo roteador


# resposta: veio inutilizável. temporaria: limite por minuto ou instabilidade. recusada: chave ou
# pedido inválido. O atendimento trata todas igual; a avaliação decide se espera ou se para.
TipoDeFalha = Literal["resposta", "temporaria", "cota_diaria", "recusada"]


class FalhaDoModelo(Exception):
    """O modelo não respondeu ou respondeu algo inutilizável."""

    def __init__(self, motivo: str, tipo: TipoDeFalha = "resposta", espera: float = 0) -> None:
        super().__init__(motivo)
        self.tipo = tipo
        self.espera = espera  # segundos pedidos pelo provedor


class Modelo(Protocol):
    nome: str

    def responder(
        self,
        instrucoes: str,
        mensagens: Sequence[Mensagem],
        ferramentas: Sequence[Ferramenta],
    ) -> Iterator[str | Resposta]:
        """Entrega os trechos de texto e, por último, uma única `Resposta` completa."""
        ...


def turno_atual(mensagens: Sequence[Mensagem]) -> Sequence[Mensagem]:
    """As mensagens a partir da última do cliente."""
    for posicao in range(len(mensagens) - 1, -1, -1):
        if mensagens[posicao]["papel"] == "cliente":
            return mensagens[posicao:]
    return mensagens
