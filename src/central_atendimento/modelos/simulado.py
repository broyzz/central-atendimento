"""Modelo simulado: escolhe ferramentas por palavras-chave e responde com textos prontos.

Serve para testar o sistema sem chave e sem custo. O acerto dele não diz nada sobre o de um modelo
real.
"""

import json
import re
import time
import unicodedata
from collections.abc import Iterator, Sequence
from typing import Any

from central_atendimento.ferramentas import Ferramenta
from central_atendimento.modelos.base import Chamada, Mensagem, Resposta, turno_atual

_NUMERO_DE_PEDIDO = re.compile(r"\b\d{4}\b")
_FALA_DE_PEDIDO = re.compile(r"\b(pedidos?|compras?|encomenda|rastreio|entregue|chegou)\b")

OFERTA_DE_HUMANO = "Posso encaminhar você para um atendente humano, se quiser."


def normalizar(texto: str) -> str:
    """Minúsculas e sem acentos."""
    decomposto = unicodedata.normalize("NFKD", texto.lower())
    return "".join(letra for letra in decomposto if not unicodedata.combining(letra))


def contar_tokens(texto: str) -> int:
    """Estimativa grosseira: 4 caracteres por token."""
    return max(1, len(texto) // 4)


class ModeloSimulado:
    def __init__(self, nome: str = "simulado", pausa_entre_trechos: float = 0.0) -> None:
        self.nome = nome
        self._pausa = pausa_entre_trechos

    def responder(
        self,
        instrucoes: str,
        mensagens: Sequence[Mensagem],
        ferramentas: Sequence[Ferramenta],
    ) -> Iterator[str | Resposta]:
        turno = turno_atual(mensagens)
        decisao = self._decidir(turno, {f.nome for f in ferramentas})
        entrada = contar_tokens(instrucoes + json.dumps(list(mensagens), ensure_ascii=False))
        if isinstance(decisao, str):
            for trecho in re.findall(r"\S+\s*", decisao):
                time.sleep(self._pausa)
                yield trecho
            yield Resposta(decisao, [], entrada, contar_tokens(decisao))
        else:
            nome, argumentos = decisao
            chamada = Chamada(id=f"chamada-{len(mensagens)}", nome=nome, argumentos=argumentos)
            yield Resposta("", [chamada], entrada, contar_tokens(json.dumps(chamada)))

    def _decidir(
        self, turno: Sequence[Mensagem], disponiveis: set[str]
    ) -> str | tuple[str, dict[str, Any]]:
        """Devolve o texto final ou a ferramenta a usar."""
        resultados = [m for m in turno if m["papel"] == "ferramenta"]
        if resultados:
            return _redigir(resultados[-1]["nome"], json.loads(resultados[-1]["texto"]))

        pergunta = normalizar(turno[0]["texto"])
        numero = _NUMERO_DE_PEDIDO.search(pergunta)
        if numero and "consultar_pedido" in disponiveis:
            return "consultar_pedido", {"numero": int(numero[0])}
        if _FALA_DE_PEDIDO.search(pergunta) and "listar_pedidos" in disponiveis:
            return "listar_pedidos", {}
        return f"Não tenho informação sobre isso. {OFERTA_DE_HUMANO}"


def _redigir(ferramenta: str, resultado: dict[str, Any]) -> str:
    if "erro" in resultado:
        return f"{resultado['erro']} {OFERTA_DE_HUMANO}"
    if ferramenta == "listar_pedidos":
        if not resultado["pedidos"]:
            return "Você ainda não tem pedidos."
        linhas = [f"{p['numero']} ({p['situacao']})" for p in resultado["pedidos"]]
        return f"Seus pedidos: {', '.join(linhas)}."
    if ferramenta == "consultar_pedido":
        itens = ", ".join(f"{i['quantidade']}x {i['produto']}" for i in resultado["itens"])
        partes = [f"O pedido {resultado['numero']} está com a situação: {resultado['situacao']}."]
        partes.append(f"Itens: {itens}. Total: R$ {resultado['total']}.")
        if resultado["entregue_em"]:
            partes.append(f"Entregue em {resultado['entregue_em']}.")
        elif resultado["rastreio"]:
            partes.append(f"Rastreio: {resultado['rastreio']}.")
        return " ".join(partes)
    return f"Não consegui concluir. {OFERTA_DE_HUMANO}"
