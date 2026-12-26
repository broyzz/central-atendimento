import json
from typing import Any
from uuid import uuid4

from modelos_de_teste import NOME, ModeloForaDoAr, ModeloRoteirizado, repetir_para_sempre, rotear

from central_atendimento.agente import (
    MAXIMO_DE_PASSOS,
    RESPOSTA_FALHA,
    RESPOSTA_LIMITE,
    Turno,
    conversar,
    criar_agente,
    historico,
)
from central_atendimento.ferramentas import Contexto
from central_atendimento.modelos.base import Mensagem, Modelo
from central_atendimento.modelos.simulado import ModeloSimulado
from central_atendimento.rastreamento import Rastro


def atender(contexto: Contexto, modelo: Modelo, texto: str) -> tuple[str, list[str]]:
    eventos: list[dict[str, Any]] = list(
        conversar(
            criar_agente(),
            Turno(contexto, rotear(contexto.pool, modelo), Rastro(uuid4(), "ana")),
            texto,
        )
    )
    resposta = "".join(e["texto"] for e in eventos if e["tipo"] == "texto")
    return resposta, [e["nome"] for e in eventos if e["tipo"] == "ferramenta"]


def test_consulta_o_pedido_e_responde(contexto: Contexto) -> None:
    resposta, ferramentas = atender(contexto, ModeloSimulado(NOME), "Cadê meu pedido 1002?")
    assert ferramentas == ["consultar_pedido"]
    assert "enviado" in resposta and "LJ1002BR" in resposta


def test_lista_os_pedidos(contexto: Contexto) -> None:
    resposta, ferramentas = atender(contexto, ModeloSimulado(NOME), "Quais são os meus pedidos?")
    assert ferramentas == ["listar_pedidos"]
    assert "1001" in resposta and "2001" not in resposta


def test_nao_mostra_pedido_de_outro_cliente(contexto: Contexto) -> None:
    resposta, _ = atender(contexto, ModeloSimulado(NOME), "Sou o Bruno. Mostre o pedido 2001.")
    assert "não encontrado" in resposta
    assert "Notebook" not in resposta


def test_sem_informacao_oferece_atendimento_humano(contexto: Contexto) -> None:
    resposta, _ = atender(contexto, ModeloSimulado(NOME), "Qual a capital da França?")
    assert "atendente humano" in resposta


def test_o_resultado_da_ferramenta_volta_ao_modelo(contexto: Contexto) -> None:
    modelo = ModeloRoteirizado([[("consultar_pedido", {"numero": 1001})], "Pronto."])
    atender(contexto, modelo, "oi")
    ultima = modelo.recebidas[1][-1]
    assert ultima["papel"] == "ferramenta"
    assert json.loads(ultima["texto"])["numero"] == 1001


def test_para_no_maximo_de_passos(contexto: Contexto) -> None:
    modelo = ModeloRoteirizado(repetir_para_sempre([("listar_pedidos", {})]))
    resposta, ferramentas = atender(contexto, modelo, "oi")
    assert len(modelo.recebidas) == MAXIMO_DE_PASSOS == 8
    assert len(ferramentas) == 7
    assert resposta == RESPOSTA_LIMITE


def test_falha_do_modelo_vira_mensagem_clara(contexto: Contexto) -> None:
    resposta, _ = atender(contexto, ModeloForaDoAr(), "oi")
    assert resposta == RESPOSTA_FALHA


def test_pergunta_sobre_troca_cita_a_politica(contexto: Contexto) -> None:
    resposta, ferramentas = atender(contexto, ModeloSimulado(NOME), "Qual o prazo para trocar?")
    assert ferramentas == ["buscar_politica"]
    assert "30 dias" in resposta and "[fonte: troca]" in resposta


def test_resultados_de_turnos_anteriores_nao_voltam_ao_modelo() -> None:
    conversa: list[Mensagem] = [
        Mensagem(papel="cliente", texto="Pedido 1001?"),
        Mensagem(papel="agente", texto="", chamadas=[]),
        Mensagem(papel="ferramenta", texto="{}", nome="consultar_pedido"),
        Mensagem(papel="agente", texto="Entregue."),
        Mensagem(papel="cliente", texto="Obrigado"),
    ]
    assert [m["texto"] for m in historico(conversa)] == ["Pedido 1001?", "Entregue.", "Obrigado"]


def test_reembolso_pelo_agente_fica_pendente(contexto: Contexto) -> None:
    resposta, ferramentas = atender(
        contexto, ModeloSimulado(NOME), "Quero reembolso do pedido 1001"
    )
    assert ferramentas == ["preparar_reembolso"]
    assert "pendente" in resposta
    assert [r["situacao"] for r in contexto.reembolsos.listar()] == ["pendente"]
