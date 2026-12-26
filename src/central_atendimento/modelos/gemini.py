"""Modelo real: Gemini, pela Interactions API, em streaming e sem guardar a conversa no Google."""

import json
from collections.abc import Iterator, Sequence
from typing import Any

import httpx
from google import genai
from google.genai import errors, types
from google.genai._interactions import APIError as ErroDeInteracao
from pydantic import ValidationError

from central_atendimento.ferramentas import Ferramenta
from central_atendimento.modelos.base import (
    MAXIMO_DE_TOKENS_DE_SAIDA,
    Chamada,
    FalhaDoModelo,
    Mensagem,
    Resposta,
    TipoDeFalha,
    turno_atual,
)

TEMPO_LIMITE_MS = 30_000


class ModeloGemini:
    def __init__(self, chave: str, nome: str, cliente_http: httpx.Client | None = None) -> None:
        self.nome = nome
        self._cliente = genai.Client(
            api_key=chave,
            http_options=types.HttpOptions(
                timeout=TEMPO_LIMITE_MS,
                # Em caso de falha, quem decide é o roteador. Sem isto, o SDK repetiria até 5 vezes.
                retry_options=types.HttpRetryOptions(attempts=1),
                httpx_client=cliente_http,
            ),
        )

    def responder(
        self,
        instrucoes: str,
        mensagens: Sequence[Mensagem],
        ferramentas: Sequence[Ferramenta],
    ) -> Iterator[str | Resposta]:
        montagem = _Montagem()
        try:
            fluxo: Any = self._cliente.interactions.create(
                model=self.nome,
                system_instruction=instrucoes,
                input=converter_mensagens(mensagens, self.nome),
                tools=[
                    {
                        "type": "function",
                        "name": f.nome,
                        "description": f.descricao,
                        "parameters": f.esquema(),
                    }
                    for f in ferramentas
                ],
                generation_config={
                    "thinking_level": "low",
                    "max_output_tokens": MAXIMO_DE_TOKENS_DE_SAIDA,
                },
                store=False,  # por padrão, o Google guardaria a conversa por até 55 dias
                stream=True,
            )
            for evento in fluxo:
                yield from montagem.receber(evento)
        except (ErroDeInteracao, errors.APIError, httpx.HTTPError, ValidationError) as erro:
            # Só o tipo e o código: a mensagem do provedor pode repetir trechos da conversa.
            codigo = getattr(erro, "status_code", None) or getattr(erro, "code", None)
            motivo = f"{type(erro).__name__} {codigo or ''}".strip()
            espera = _espera_pedida(getattr(erro, "response", None))
            raise FalhaDoModelo(motivo, _classificar(erro, codigo), espera) from erro
        yield montagem.concluir()


def _classificar(erro: Exception, codigo: Any) -> TipoDeFalha:
    """Códigos de https://aistudio.google.com/docs/api-errors, lidos em 2026-12-26."""
    if isinstance(erro, ValidationError):
        return "resposta"
    corpo = getattr(erro, "body", None)
    detalhe = corpo.get("error") if isinstance(corpo, dict) else None
    if isinstance(detalhe, dict) and detalhe.get("code") == "quota_exceeded":
        return "cota_diaria"
    # Sem código HTTP, a conexão falhou ou passou do tempo.
    if not isinstance(codigo, int) or codigo in (408, 409, 429) or codigo >= 500:
        return "temporaria"
    return "recusada"


def _espera_pedida(resposta: Any) -> float:
    """O cabeçalho Retry-After em segundos, se vier. A documentação não o garante."""
    valor = resposta.headers.get("retry-after", "") if resposta is not None else ""
    return float(valor) if valor.isdecimal() else 0.0


def converter_mensagens(mensagens: Sequence[Mensagem], modelo: str) -> list[dict[str, Any]]:
    """Converte para os passos da Interactions API.

    Os passos que este mesmo modelo gerou no turno voltam intactos, porque trazem assinaturas do
    raciocínio. Os gerados por outro modelo (depois de uma troca) viram texto.
    """
    inicio_do_turno = len(mensagens) - len(turno_atual(mensagens))
    passos: list[dict[str, Any]] = []
    intactas: set[str] = set()
    for posicao, mensagem in enumerate(mensagens):
        if mensagem["papel"] == "cliente":
            passos.append(_texto("user_input", mensagem["texto"]))
        elif mensagem["papel"] == "ferramenta":
            nome, id = mensagem.get("nome", ""), mensagem.get("chamada_id", "")
            if id in intactas:
                resultado = [{"type": "text", "text": mensagem["texto"]}]
                passos.append(
                    {"type": "function_result", "name": nome, "call_id": id, "result": resultado}
                )
            else:
                passos.append(
                    _texto("user_input", f"[Resultado de {nome}, já executada] {mensagem['texto']}")
                )
        elif (
            posicao > inicio_do_turno
            and mensagem.get("modelo") == modelo
            and mensagem.get("passos_originais")
        ):
            passos.extend(mensagem["passos_originais"])
            intactas.update(c["id"] for c in mensagem.get("chamadas", []))
        elif mensagem["texto"]:
            passos.append(_texto("model_output", mensagem["texto"]))
    return passos


def _texto(tipo: str, texto: str) -> dict[str, Any]:
    return {"type": tipo, "content": [{"type": "text", "text": texto}]}


class _Montagem:
    """Junta os eventos do streaming em uma resposta completa."""

    def __init__(self) -> None:
        self._passos: dict[int, dict[str, Any]] = {}
        self._argumentos: dict[int, str] = {}
        self._final: Any = None

    def receber(self, evento: Any) -> Iterator[str]:
        # Eventos e passos desconhecidos são ignorados, como a documentação recomenda.
        if evento.event_type == "step.start":
            if evento.step.type in ("model_output", "thought", "function_call"):
                self._passos[evento.index] = evento.step.model_dump(exclude_none=True)
                if evento.step.type == "model_output":
                    inicio = "".join(
                        c.get("text", "") for c in self._passos[evento.index].get("content", [])
                    )
                    self._passos[evento.index] = _texto("model_output", inicio)
                    if inicio:
                        yield inicio
        elif evento.event_type == "step.delta" and evento.index in self._passos:
            passo, delta = self._passos[evento.index], evento.delta
            if delta.type == "text" and passo["type"] == "model_output":
                passo["content"][0]["text"] += delta.text
                yield delta.text
            elif delta.type == "arguments_delta":
                parte = self._argumentos.get(evento.index, "")
                self._argumentos[evento.index] = parte + (delta.arguments or "")
            elif delta.type == "thought_signature":
                passo["signature"] = delta.signature
        elif evento.event_type == "interaction.completed":
            self._final = evento.interaction
        elif evento.event_type == "error":
            codigo = evento.error and evento.error.code
            tipo: TipoDeFalha = "cota_diaria" if codigo == "quota_exceeded" else "temporaria"
            raise FalhaDoModelo(f"erro no streaming: {codigo}", tipo)

    def concluir(self) -> Resposta:
        if self._final is None:
            raise FalhaDoModelo("o streaming terminou antes do fim")
        if self._final.status not in ("completed", "requires_action"):
            raise FalhaDoModelo(f"terminou com a situação {self._final.status!r}")
        for indice, argumentos in self._argumentos.items():
            try:
                self._passos[indice]["arguments"] = json.loads(argumentos)
            except json.JSONDecodeError as erro:
                raise FalhaDoModelo("argumentos que não são JSON") from erro
        passos = [self._passos[indice] for indice in sorted(self._passos)]
        texto = "".join(p["content"][0]["text"] for p in passos if p["type"] == "model_output")
        chamadas = [
            Chamada(id=p["id"], nome=p["name"], argumentos=p.get("arguments") or {})
            for p in passos
            if p["type"] == "function_call"
        ]
        if not texto and not chamadas:
            raise FalhaDoModelo("resposta vazia")
        uso = self._final.usage
        return Resposta(
            texto=texto,
            chamadas=chamadas,
            tokens_entrada=(uso and uso.total_input_tokens) or 0,
            tokens_saida=((uso and uso.total_output_tokens) or 0)
            + ((uso and uso.total_thought_tokens) or 0),
            passos_originais=passos if chamadas else [],
        )
