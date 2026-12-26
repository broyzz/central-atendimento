"""Chamadas espaçadas e com nova tentativa, para a avaliação caber no nível gratuito.

No atendimento, uma falha troca de modelo na hora. Na avaliação, isso contaria o limite de chamadas
como erro do agente. Aqui, o que é passageiro espera e repete, e o resto interrompe a medição.
"""

import time
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, field
from typing import Any

from central_atendimento.ferramentas import Ferramenta
from central_atendimento.modelos.base import FalhaDoModelo, Mensagem, Modelo, Resposta
from central_atendimento.rastreamento import Rastro
from central_atendimento.roteador import Roteador

# Segundos antes de cada nova tentativa. A soma passa de um minuto, a janela do limite por minuto.
ESPERAS = (10, 20, 40, 60, 60)

ORIENTACAO = {
    "temporaria": "O serviço continuou indisponível ou limitado. Tente mais tarde ou aumente"
    " --pausa.",
    "cota_diaria": "A cota diária acabou. Ela volta à meia-noite no horário do Pacífico.",
    "recusada": "O Gemini recusou o pedido. Confira a chave, o nome dos modelos e o projeto.",
}


class AvaliacaoInterrompida(Exception):
    """O serviço não deixou continuar. Os números seriam do limite de uso, e não do agente."""


@dataclass(frozen=True)
class RoteadorPaciente(Roteador):
    pausa: float = 0  # segundos entre duas chamadas ao mesmo modelo
    esperar: Callable[[float], None] = time.sleep
    _ultima: dict[str, float] = field(default_factory=dict)

    def _chamar(
        self,
        modelo: Modelo,
        rastro: Rastro,
        motivo: str,
        instrucoes: str,
        mensagens: Sequence[Mensagem],
        ferramentas: Sequence[Ferramenta],
    ) -> Iterator[dict[str, Any] | Resposta]:
        pedido = (motivo, instrucoes, mensagens, ferramentas)
        inicio = time.perf_counter()
        for espera in (*ESPERAS, None):
            if modelo.nome in self._ultima:
                falta = self._ultima[modelo.nome] + self.pausa - time.perf_counter()
                if falta > 0:
                    self.esperar(falta)
            self._ultima[modelo.nome] = time.perf_counter()
            # Esperas e tentativas perdidas não são tempo de atendimento.
            rastro.descontar(time.perf_counter() - inicio)
            inicio, enviou_texto = time.perf_counter(), False
            try:
                for parte in super()._chamar(modelo, rastro, *pedido):
                    enviou_texto = enviou_texto or not isinstance(parte, Resposta)
                    yield parte
                return
            except FalhaDoModelo as falha:
                # Resposta ruim ou cortada no meio é falha do modelo: segue para o plano B.
                if falha.tipo == "resposta" or enviou_texto:
                    raise
                if falha.tipo != "temporaria" or espera is None:
                    raise AvaliacaoInterrompida(
                        f"{modelo.nome}: {falha}. {ORIENTACAO[falha.tipo]}"
                    ) from falha
                segundos = max(espera, falha.espera)
                print(f"  {falha}: nova tentativa em {segundos:.0f} s", flush=True)
                self.esperar(segundos)
