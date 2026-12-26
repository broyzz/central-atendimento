"""Escolhe o modelo de cada passo, troca em caso de falha e respeita o orçamento.

Começa pelo barato. Usa o forte quando a tarefa exige, por regras simples e visíveis, ou quando o
barato falha.
"""

import json
import time
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, replace
from typing import Any

from central_atendimento.banco import Pool
from central_atendimento.config import Settings
from central_atendimento.ferramentas import Ferramenta
from central_atendimento.modelos import criar_modelo
from central_atendimento.modelos.base import (
    MAXIMO_DE_TOKENS_DE_SAIDA,
    FalhaDoModelo,
    Mensagem,
    Modelo,
    Resposta,
    turno_atual,
)
from central_atendimento.modelos.precos import calcular_custo
from central_atendimento.orcamento import Orcamento
from central_atendimento.rastreamento import Etapa, Rastro

MENSAGEM_LONGA = 400
PASSOS_DO_BARATO = 4


def exige_modelo_forte(passo: int, mensagens: Sequence[Mensagem]) -> str | None:
    """O motivo para usar o modelo forte, ou None para usar o barato."""
    turno = turno_atual(mensagens)
    if len(turno[0]["texto"]) > MENSAGEM_LONGA:
        return "mensagem longa"
    if passo > PASSOS_DO_BARATO:
        return "muitos passos"
    if any(m.get("chamada_invalida") for m in turno):
        return "ferramenta usada de forma errada"
    return None


@dataclass(frozen=True)
class Roteador:
    barato: Modelo
    forte: Modelo
    orcamento: Orcamento

    def responder(
        self,
        rastro: Rastro,
        passo: int,
        instrucoes: str,
        mensagens: Sequence[Mensagem],
        ferramentas: Sequence[Ferramenta],
    ) -> Iterator[dict[str, Any] | Resposta]:
        """Entrega eventos de texto e, por último, a resposta completa.

        O evento `descartar` avisa que o texto deste passo não vale: o modelo falhou no meio e outro
        vai responder desde o começo.
        """
        motivo = exige_modelo_forte(passo, mensagens)
        primeiro, segundo = (self.forte, self.barato) if motivo else (self.barato, self.forte)
        pedido = (instrucoes, mensagens, ferramentas)
        try:
            yield from self._chamar(primeiro, rastro, motivo or "padrão", *pedido)
        except FalhaDoModelo as falha:
            troca = {"de": primeiro.nome, "para": segundo.nome, "motivo": str(falha)}
            rastro.anotar(Etapa("troca", segundo.nome, detalhes=troca))
            yield from self._chamar(segundo, rastro, "plano B", *pedido)

    def _chamar(
        self,
        modelo: Modelo,
        rastro: Rastro,
        motivo: str,
        instrucoes: str,
        mensagens: Sequence[Mensagem],
        ferramentas: Sequence[Ferramenta],
    ) -> Iterator[dict[str, Any] | Resposta]:
        maximo = custo_maximo(modelo, instrucoes, mensagens, ferramentas)
        reserva = self.orcamento.reservar(rastro.cliente_id, maximo)
        inicio, custo, enviou_texto = time.perf_counter(), 0.0, False
        try:
            resposta: Resposta | None = None
            for parte in modelo.responder(instrucoes, mensagens, ferramentas):
                if isinstance(parte, Resposta):
                    resposta = parte
                else:
                    enviou_texto = True
                    yield {"tipo": "texto", "texto": parte}
            if resposta is None:
                raise FalhaDoModelo("o modelo terminou sem uma resposta completa")
            custo = calcular_custo(modelo.nome, resposta.tokens_entrada, resposta.tokens_saida)
        except FalhaDoModelo as falha:
            duracao = round((time.perf_counter() - inicio) * 1000)
            rastro.anotar(Etapa("falha", modelo.nome, duracao, detalhes={"motivo": str(falha)}))
            if enviou_texto:
                yield {"tipo": "descartar"}
            raise
        finally:
            self.orcamento.acertar(reserva, custo)
        rastro.anotar(
            Etapa(
                "modelo",
                modelo.nome,
                round((time.perf_counter() - inicio) * 1000),
                resposta.tokens_entrada,
                resposta.tokens_saida,
                custo,
                {"escolha": motivo},
            )
        )
        yield replace(resposta, modelo=modelo.nome)


def custo_maximo(
    modelo: Modelo,
    instrucoes: str,
    mensagens: Sequence[Mensagem],
    ferramentas: Sequence[Ferramenta],
) -> float:
    """Estimativa por cima: 3 caracteres por token na entrada e a saída no tamanho máximo."""
    letras = len(instrucoes) + len(json.dumps(list(mensagens), ensure_ascii=False))
    letras += sum(len(f.descricao) + len(json.dumps(f.esquema())) for f in ferramentas)
    return calcular_custo(modelo.nome, letras // 3, MAXIMO_DE_TOKENS_DE_SAIDA)


def criar_roteador(settings: Settings, pool: Pool) -> Roteador:
    return Roteador(
        barato=criar_modelo(settings, settings.modelo_barato),
        forte=criar_modelo(settings, settings.modelo_forte),
        orcamento=Orcamento(pool, settings.orcamento_diario_usd),
    )
