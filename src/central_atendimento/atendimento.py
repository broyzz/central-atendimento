"""Atende uma mensagem do começo ao fim: memória, agente e o que fica registrado."""

import json
import re
from collections.abc import Iterator, Sequence
from typing import Any
from uuid import UUID

from langgraph.checkpoint.postgres import PostgresSaver

from central_atendimento.acesso import Cliente
from central_atendimento.agente import Turno, conversar, criar_agente
from central_atendimento.banco import Pool
from central_atendimento.ferramentas import Contexto
from central_atendimento.memoria import Memoria, descrever_fato, id_dos_checkpoints
from central_atendimento.modelos.base import Mensagem, Modelo, turno_atual
from central_atendimento.privacidade import ocultar_dados_pessoais
from central_atendimento.rastreamento import Rastro, gravar_rastro
from central_atendimento.reembolsos import Reembolsos

_CITACAO = re.compile(r"\[fonte: ?([\w-]+)\]")


class Atendimento:
    def __init__(self, pool: Pool, modelo: Modelo) -> None:
        self._pool = pool
        self._modelo = modelo
        self.memoria = Memoria(pool)
        self.reembolsos = Reembolsos(pool)
        self._agente = criar_agente(checkpointer=PostgresSaver(pool))

    def atender(self, cliente: Cliente, conversa: UUID, texto: str) -> Iterator[dict[str, Any]]:
        """Entrega os eventos da resposta. A conversa já deve estar reservada com `ocupar`."""
        fatos: list[str] = []
        rastro = Rastro(conversa, cliente.id)
        try:
            turno = Turno(
                Contexto(self._pool, cliente, self.reembolsos, self.memoria),
                self._modelo,
                rastro,
                self.memoria.carregar(cliente.id, conversa),
            )
            # O CPF e o e-mail saem antes de tudo: modelo, checkpoints, logs e rastreamento.
            texto = ocultar_dados_pessoais(texto)
            mensagens: Sequence[Mensagem] = ()
            for evento in conversar(self._agente, turno, texto, id_dos_checkpoints(conversa)):
                if evento["tipo"] == "estado":
                    mensagens = turno_atual(evento["mensagens"])
                    continue
                if evento["tipo"] == "texto":
                    rastro.marcar_primeiro_trecho()
                yield evento
            fatos = _extrair_fatos(mensagens)
            fim = {"tipo": "fim", "fontes": conferir_fontes(mensagens)}
        except Exception:
            rastro.situacao = "erro"
            raise
        finally:
            gravar_rastro(self._pool, rastro)
            self.memoria.liberar(conversa, fatos)
        # Só depois de liberar, para o cliente poder responder assim que receber o fim.
        yield fim


def _resultados(mensagens: Sequence[Mensagem]) -> list[tuple[str, dict[str, Any]]]:
    return [
        (m.get("nome", ""), json.loads(m["texto"])) for m in mensagens if m["papel"] == "ferramenta"
    ]


def _extrair_fatos(mensagens: Sequence[Mensagem]) -> list[str]:
    fatos = [descrever_fato(nome, resultado) for nome, resultado in _resultados(mensagens)]
    return [fato for fato in fatos if fato]


def conferir_fontes(mensagens: Sequence[Mensagem]) -> list[str]:
    """As políticas citadas na resposta que foram mesmo consultadas neste turno."""
    consultadas = {
        politica["id"]
        for nome, resultado in _resultados(mensagens)
        if nome == "buscar_politica"
        for politica in resultado.get("politicas", [])
    }
    citadas = _CITACAO.findall(mensagens[-1]["texto"]) if mensagens else []
    return [id for id in dict.fromkeys(citadas) if id in consultadas]
