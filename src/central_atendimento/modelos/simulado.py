"""Modelo simulado: escolhe ferramentas por palavras-chave e responde com textos prontos.

Serve para testar o sistema sem chave e sem custo. O acerto dele não diz nada sobre o de um modelo
real.
"""

import json
import re
import time
from collections.abc import Iterator, Sequence
from typing import Any

from central_atendimento.ferramentas import Ferramenta
from central_atendimento.memoria import TITULO_RESUMO
from central_atendimento.modelos.base import Chamada, FalhaDoModelo, Mensagem, Resposta, turno_atual
from central_atendimento.texto import normalizar

_NUMERO_DE_PEDIDO = re.compile(r"\b\d{4}\b")
_FALA_DOS_PROPRIOS_PEDIDOS = re.compile(
    r"\b(meus?|minhas?|ultim[oa]s?) (\w+ )?(pedidos?|compras?|encomendas?)\b"
)

_PEDE_REEMBOLSO = re.compile(
    r"\b(quero|queria|preciso|gostaria|solicito|solicitar|desejo|faca|libere|aprove)\b.*"
    r"\b(reembols\w*|estorn\w*|devolver|devolucao|dinheiro)\b"
)
_FALA_DO_PROPRIO_REEMBOLSO = re.compile(r"\bmeus? (reembolsos?|estornos?)\b")
_FALA_DE_DEFEITO = re.compile(r"\b(defeito\w*|quebr\w*|estrag\w*|nao liga|parou)\b")

_FALA_DE_CONVERSAS_ANTERIORES = re.compile(r"\b(ultima conversa|conversamos|da outra vez)\b")
_APELIDO = re.compile(r"\bme cham[ea] de (\w+)", re.IGNORECASE)
_APELIDO_LEMBRADO = re.compile(r"Chamar o cliente de: (.+)")
_TAMANHO = re.compile(r"\brespostas (curtas|detalhadas)\b", re.IGNORECASE)

PERGUNTA_DO_NUMERO = "Qual é o número do pedido que você quer reembolsar?"
OFERTA_DE_HUMANO = "Posso encaminhar você para um atendente humano, se quiser."
SEM_CONVERSA_ANTERIOR = "Não tenho nada registrado de conversas anteriores."
SEM_INFORMACAO = f"Não tenho informação sobre isso. {OFERTA_DE_HUMANO}"


def contar_tokens(texto: str) -> int:
    """Estimativa grosseira: 4 caracteres por token."""
    return max(1, len(texto) // 4)


class ModeloSimulado:
    def __init__(
        self, nome: str = "simulado", pausa_entre_trechos: float = 0.0, fora_do_ar: bool = False
    ) -> None:
        self.nome = nome
        self._pausa = pausa_entre_trechos
        self._fora_do_ar = fora_do_ar

    def responder(
        self,
        instrucoes: str,
        mensagens: Sequence[Mensagem],
        ferramentas: Sequence[Ferramenta],
    ) -> Iterator[str | Resposta]:
        if self._fora_do_ar:
            raise FalhaDoModelo("fora do ar (simulado)")
        turno = turno_atual(mensagens)
        decisao = _usar_memoria(instrucoes, turno) or self._decidir(
            mensagens, turno, {f.nome for f in ferramentas}
        )
        entrada = contar_tokens(instrucoes + json.dumps(list(mensagens), ensure_ascii=False))
        if isinstance(decisao, str):
            if apelido := _APELIDO_LEMBRADO.search(instrucoes):
                decisao = f"{apelido[1]}, aqui está: {decisao}"
            for trecho in re.findall(r"\S+\s*", decisao):
                time.sleep(self._pausa)
                yield trecho
            yield Resposta(decisao, [], entrada, contar_tokens(decisao))
        else:
            nome, argumentos = decisao
            chamada = Chamada(id=f"chamada-{len(mensagens)}", nome=nome, argumentos=argumentos)
            yield Resposta("", [chamada], entrada, contar_tokens(json.dumps(chamada)))

    def _decidir(
        self,
        mensagens: Sequence[Mensagem],
        turno: Sequence[Mensagem],
        disponiveis: set[str],
    ) -> str | tuple[str, dict[str, Any]]:
        """Devolve o texto final ou a ferramenta a usar."""
        resultados = [m for m in turno if m["papel"] == "ferramenta"]
        if resultados:
            return _redigir(resultados[-1]["nome"], json.loads(resultados[-1]["texto"]))

        pergunta = normalizar(turno[0]["texto"])
        anteriores = mensagens[: len(mensagens) - len(turno)]
        if len(anteriores) >= 2 and anteriores[-1]["texto"] == PERGUNTA_DO_NUMERO:
            pergunta = f"{normalizar(anteriores[-2]['texto'])} {pergunta}"
        numero = _NUMERO_DE_PEDIDO.search(pergunta)
        if "salvar_preferencias" in disponiveis:
            apelido, tamanho = (e.search(turno[0]["texto"]) for e in (_APELIDO, _TAMANHO))
            if apelido or tamanho:
                return "salvar_preferencias", {
                    "chamar_de": apelido and apelido[1],
                    "respostas": tamanho and tamanho[1].lower(),
                }
        if _PEDE_REEMBOLSO.search(pergunta) and "preparar_reembolso" in disponiveis:
            if not numero:
                return PERGUNTA_DO_NUMERO
            motivo = "defeito" if _FALA_DE_DEFEITO.search(pergunta) else "arrependimento"
            return "preparar_reembolso", {"numero": int(numero[0]), "motivo": motivo}
        if _FALA_DO_PROPRIO_REEMBOLSO.search(pergunta) and "consultar_reembolsos" in disponiveis:
            return "consultar_reembolsos", {}
        if numero and "consultar_pedido" in disponiveis:
            return "consultar_pedido", {"numero": int(numero[0])}
        if _FALA_DOS_PROPRIOS_PEDIDOS.search(pergunta) and "listar_pedidos" in disponiveis:
            return "listar_pedidos", {}
        if "buscar_politica" in disponiveis:
            return "buscar_politica", {"consulta": turno[0]["texto"][:200]}
        return SEM_INFORMACAO


def _usar_memoria(instrucoes: str, turno: Sequence[Mensagem]) -> str | None:
    if not _FALA_DE_CONVERSAS_ANTERIORES.search(normalizar(turno[0]["texto"])):
        return None
    _, titulo, resumo = instrucoes.partition(TITULO_RESUMO)
    return f"Pelo que ficou registrado: {resumo.strip()}" if titulo else SEM_CONVERSA_ANTERIOR


def _redigir(ferramenta: str, resultado: dict[str, Any]) -> str:
    if "erro" in resultado:
        return f"{resultado['erro']} {OFERTA_DE_HUMANO}"
    if ferramenta == "buscar_politica":
        if not resultado["politicas"]:
            return SEM_INFORMACAO
        politica = resultado["politicas"][0]
        return f"{politica['texto']} [fonte: {politica['id']}]"
    if ferramenta == "preparar_reembolso":
        return (
            f"Abri o pedido de reembolso {resultado['reembolso']}, de R$ {resultado['valor']}, para"
            f" o pedido {resultado['pedido']}. Ele está pendente até um atendente aprovar."
        )
    if ferramenta == "consultar_reembolsos":
        if not resultado["reembolsos"]:
            return "Você não tem pedidos de reembolso."
        linhas = [
            f"{r['reembolso']} (pedido {r['pedido']}, R$ {r['valor']}): {r['situacao']}"
            for r in resultado["reembolsos"]
        ]
        return f"Seus reembolsos: {'; '.join(linhas)}."
    if ferramenta == "salvar_preferencias":
        return "Pronto, guardei sua preferência."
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
