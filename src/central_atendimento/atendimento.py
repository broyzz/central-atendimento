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
from central_atendimento.cache import CacheDeRespostas, RespostaGuardada
from central_atendimento.ferramentas import Contexto
from central_atendimento.memoria import (
    Memoria,
    configurar_thread,
    descrever_fato,
    id_dos_checkpoints,
)
from central_atendimento.modelos.base import Mensagem, turno_atual
from central_atendimento.perfis import AGENTE_UNICO, ENCAMINHAR, Equipe
from central_atendimento.privacidade import ocultar_dados_pessoais
from central_atendimento.rastreamento import Etapa, Rastro, gravar_rastro
from central_atendimento.reembolsos import Reembolsos
from central_atendimento.roteador import Roteador

_CITACAO = re.compile(r"\[fonte: ?([\w-]+)\]")


class Atendimento:
    def __init__(
        self,
        pool: Pool,
        roteador: Roteador,
        cache: CacheDeRespostas | None = None,
        equipe: Equipe = AGENTE_UNICO,
    ) -> None:
        self._pool = pool
        self._roteador = roteador
        self._cache = cache
        self._equipe = equipe
        self.memoria = Memoria(pool)
        self.reembolsos = Reembolsos(pool)
        self._agente = criar_agente(equipe, PostgresSaver(pool))

    def atender(self, cliente: Cliente, conversa: UUID, texto: str) -> Iterator[dict[str, Any]]:
        """Entrega os eventos da resposta. A conversa já deve estar reservada com `ocupar`."""
        fatos: list[str] = []
        rastro = Rastro(conversa, cliente.id, self._equipe.versao)
        try:
            memoria = self.memoria.carregar(cliente.id, conversa)
            # O CPF e o e-mail saem antes de tudo: modelo, checkpoints, logs e rastreamento.
            texto = ocultar_dados_pessoais(texto)
            chave = self._chave_do_cache(conversa, texto, memoria)
            guardada = self._cache.ler(chave) if self._cache and chave else None
            if guardada:
                rastro.anotar(Etapa("cache", "resposta reaproveitada"))
            turno = Turno(
                Contexto(self._pool, cliente, self.reembolsos, self.memoria),
                self._roteador,
                rastro,
                memoria,
                guardada.texto if guardada else "",
            )
            mensagens: Sequence[Mensagem] = ()
            for evento in conversar(
                self._agente, turno, texto, id_dos_checkpoints(conversa), self._equipe.inicial
            ):
                if evento["tipo"] == "estado":
                    mensagens = turno_atual(evento["mensagens"])
                    continue
                if evento["tipo"] == "texto":
                    rastro.marcar_primeiro_trecho()
                yield evento
            if guardada:
                fontes, fatos = guardada.fontes, guardada.fatos
            else:
                fontes, fatos = conferir_fontes(mensagens), _extrair_fatos(mensagens)
                if self._cache and chave and _serve_para_todos(rastro, mensagens, fontes):
                    nova = RespostaGuardada(mensagens[-1]["texto"], fontes, fatos)
                    self._cache.guardar(chave, nova)
            fim = {"tipo": "fim", "fontes": fontes}
        except Exception:
            rastro.situacao = "erro"
            raise
        finally:
            gravar_rastro(self._pool, rastro)
            self.memoria.liberar(conversa, fatos)
        # Só depois de liberar, para o cliente poder responder assim que receber o fim.
        yield fim

    def _chave_do_cache(self, conversa: UUID, texto: str, memoria: str) -> str | None:
        """Só há chave no começo de uma conversa sem memória: o contexto mudaria a resposta."""
        if self._cache is None or memoria:
            return None
        chave = self._cache.chave(texto)
        if chave and self._agente.get_state(configurar_thread(conversa)).values:
            return None
        return chave


def _serve_para_todos(rastro: Rastro, mensagens: Sequence[Mensagem], fontes: list[str]) -> bool:
    """Resposta completa que só consultou políticas e citou ao menos uma."""
    usadas = {nome for nome, _ in _resultados(mensagens)} - {ENCAMINHAR.nome}
    return rastro.situacao == "concluida" and usadas == {"buscar_politica"} and bool(fontes)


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
