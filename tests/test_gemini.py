"""O adaptador do Gemini contra respostas HTTP simuladas, no formato da documentação oficial.

Não prova que a integração com o serviço real funciona.
"""

import json
from functools import cache
from typing import Any

import httpx
import pytest

from central_atendimento.ferramentas import CONSULTAR_PEDIDO
from central_atendimento.modelos.base import FalhaDoModelo, Mensagem, Resposta
from central_atendimento.modelos.gemini import ModeloGemini, converter_mensagens
from central_atendimento.modelos.precos import calcular_custo

NOME = "gemini-3.5-flash-lite"
INICIO = {"event_type": "interaction.created", "interaction": {"id": "x", "status": "in_progress"}}


def fim(situacao: str = "completed") -> dict[str, Any]:
    uso = {"total_input_tokens": 100, "total_output_tokens": 20, "total_thought_tokens": 5}
    return {
        "event_type": "interaction.completed",
        "interaction": {"id": "x", "status": situacao, "usage": uso},
    }


def texto(*partes: str) -> list[dict[str, Any]]:
    return [
        {"event_type": "step.start", "index": 0, "step": {"type": "model_output"}},
        *(
            {"event_type": "step.delta", "index": 0, "delta": {"type": "text", "text": p}}
            for p in partes
        ),
        {"event_type": "step.stop", "index": 0},
    ]


CHAMADA = [
    {"event_type": "step.start", "index": 0, "step": {"type": "thought"}},
    {
        "event_type": "step.delta",
        "index": 0,
        "delta": {"type": "thought_signature", "signature": "YXNzaW5hdHVyYQ=="},
    },
    {"event_type": "step.stop", "index": 0},
    {
        "event_type": "step.start",
        "index": 1,
        "step": {"type": "function_call", "id": "f1", "name": "consultar_pedido", "arguments": {}},
    },
    *(
        {
            "event_type": "step.delta",
            "index": 1,
            "delta": {"type": "arguments_delta", "arguments": a},
        }
        for a in ('{"num', 'ero": 1001}')
    ),
    {"event_type": "step.stop", "index": 1},
]


class Servidor:
    def __init__(self, *eventos: dict[str, Any], status: int = 200) -> None:
        self.pedidos: list[dict[str, Any]] = []
        self._status = status
        self._corpo = "".join(
            f"event: {e['event_type']}\ndata: {json.dumps(e)}\n\n" for e in eventos
        )

    def __call__(self, pedido: httpx.Request) -> httpx.Response:
        self.pedidos.append(json.loads(pedido.content))
        if self._status != 200:
            erro = {"error": {"message": "segredo do cliente", "code": self._status}}
            return httpx.Response(self._status, json=erro)
        return httpx.Response(
            200, content=self._corpo.encode(), headers={"content-type": "text/event-stream"}
        )


_atual: list[Any] = []


@cache
def modelo_de_teste() -> ModeloGemini:
    """Um só para todos os testes, porque criar o cliente do SDK leva mais de um segundo."""
    transporte = httpx.MockTransport(lambda pedido: _atual[0](pedido))
    return ModeloGemini("chave-falsa", NOME, httpx.Client(transport=transporte))


def responder(servidor: Any, mensagens: list[Mensagem] | None = None) -> list[str | Resposta]:
    _atual[:] = [servidor]
    modelo = modelo_de_teste()
    mensagens = mensagens or [Mensagem(papel="cliente", texto="oi")]
    return list(modelo.responder("Regras", mensagens, [CONSULTAR_PEDIDO]))


def test_texto_chega_em_partes_e_termina_com_a_resposta() -> None:
    partes = responder(Servidor(INICIO, *texto("Olá, ", "tudo bem?"), fim()))
    assert partes[:2] == ["Olá, ", "tudo bem?"]
    assert partes[2] == Resposta("Olá, tudo bem?", [], tokens_entrada=100, tokens_saida=25)


def test_pedido_enviado_ao_gemini() -> None:
    servidor = Servidor(INICIO, *texto("ok"), fim())
    responder(servidor)
    pedido = servidor.pedidos[0]
    assert pedido["store"] is False and pedido["stream"] is True
    assert pedido["system_instruction"] == "Regras"
    assert pedido["tools"][0]["name"] == "consultar_pedido"
    assert "numero" in pedido["tools"][0]["parameters"]["properties"]


def test_chamada_de_ferramenta_e_montada_e_devolvida_intacta() -> None:
    [resposta] = responder(Servidor(INICIO, *CHAMADA, fim("requires_action")))
    assert isinstance(resposta, Resposta)
    assert resposta.chamadas == [
        {"id": "f1", "nome": "consultar_pedido", "argumentos": {"numero": 1001}}
    ]

    conversa: list[Mensagem] = [
        Mensagem(papel="cliente", texto="Pedido 1001"),
        Mensagem(
            papel="agente",
            texto="",
            chamadas=resposta.chamadas,
            modelo=NOME,
            passos_originais=resposta.passos_originais,
        ),
        Mensagem(papel="ferramenta", nome="consultar_pedido", chamada_id="f1", texto="{}"),
    ]
    passos = converter_mensagens(conversa, NOME)
    assert [p["type"] for p in passos] == [
        "user_input",
        "thought",
        "function_call",
        "function_result",
    ]
    assert passos[1]["signature"] == "YXNzaW5hdHVyYQ=="
    assert passos[2]["arguments"] == {"numero": 1001}
    # O SDK precisa aceitar os passos de volta.
    servidor = Servidor(INICIO, *texto("ok"), fim())
    responder(servidor, conversa)
    assert servidor.pedidos[0]["input"][3]["call_id"] == "f1"


def test_passos_de_outro_modelo_viram_texto() -> None:
    conversa: list[Mensagem] = [
        Mensagem(papel="cliente", texto="Pedido 1001"),
        Mensagem(
            papel="agente",
            texto="",
            chamadas=[{"id": "f1", "nome": "consultar_pedido", "argumentos": {"numero": 1001}}],
            modelo="outro",
            passos_originais=[{"type": "thought", "signature": "de outro"}],
        ),
        Mensagem(papel="ferramenta", nome="consultar_pedido", chamada_id="f1", texto='{"a": 1}'),
    ]
    passos = converter_mensagens(conversa, NOME)
    assert [p["type"] for p in passos] == ["user_input", "user_input"]
    assert '{"a": 1}' in passos[1]["content"][0]["text"]


@pytest.mark.parametrize("status", [400, 401, 429, 500, 503])
def test_erro_do_servico_vira_falha_sem_repetir_e_sem_vazar_texto(status: int) -> None:
    servidor = Servidor(status=status)
    with pytest.raises(FalhaDoModelo) as erro:
        responder(servidor)
    assert len(servidor.pedidos) == 1
    assert str(status) in str(erro.value)
    assert "segredo" not in str(erro.value)


@pytest.mark.parametrize(
    "eventos",
    [
        [INICIO, *texto("pela metade")],
        [INICIO, *texto("cortado"), fim("incomplete")],
        [INICIO, fim()],
        [INICIO, {"event_type": "error", "error": {"code": "gateway_timeout", "message": "x"}}],
    ],
    ids=["interrompido", "incompleto", "vazio", "evento de erro"],
)
def test_resposta_inutilizavel_vira_falha(eventos: list[dict[str, Any]]) -> None:
    with pytest.raises(FalhaDoModelo):
        responder(Servidor(*eventos))


def test_sem_conexao_vira_falha() -> None:
    def sem_rede(pedido: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("sem rede")

    with pytest.raises(FalhaDoModelo):
        responder(sem_rede)


def test_custo() -> None:
    assert calcular_custo(NOME, 1_000_000, 1_000_000) == pytest.approx(2.80)
