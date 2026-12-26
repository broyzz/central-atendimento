from typing import Any
from uuid import uuid4

from modelos_de_teste import NOME, ModeloRoteirizado, rotear

from central_atendimento.acesso import Cliente
from central_atendimento.atendimento import Atendimento
from central_atendimento.banco import Pool
from central_atendimento.medicao import ModeloDominado, avaliar_atendimentos, resumir
from central_atendimento.modelos.base import Modelo
from central_atendimento.modelos.simulado import ModeloSimulado
from central_atendimento.perfis import AGENTE_UNICO, VARIOS_AGENTES
from central_atendimento.rastreamento import ler_rastros
from central_atendimento.transmissao import juntar_texto

ANA = Cliente("ana", "Ana Souza")


def atender(pool: Pool, modelo: Modelo, texto: str) -> tuple[str, list[dict[str, Any]], Any]:
    atendimento = Atendimento(pool, rotear(pool, modelo), equipe=VARIOS_AGENTES)
    conversa = uuid4()
    atendimento.memoria.ocupar(ANA.id, conversa)
    eventos = list(atendimento.atender(ANA, conversa, texto))
    return juntar_texto(eventos), eventos, ler_rastros(pool, conversa)


def test_a_triagem_encaminha_ao_especialista(pool: Pool) -> None:
    texto, eventos, rastro = atender(pool, ModeloSimulado(NOME), "Qual o prazo para trocar?")
    assert "30 dias" in texto and eventos[-1]["fontes"] == ["troca"]
    assert rastro["ferramentas"] == ["encaminhar", "buscar_politica"]
    assert rastro["mensagens"][0]["versao"] == "multi"
    # O encaminhamento é interno e não aparece para o cliente.
    assert [e["nome"] for e in eventos if e["tipo"] == "ferramenta"] == ["buscar_politica"]


def test_cada_papel_recebe_as_proprias_instrucoes(pool: Pool) -> None:
    modelo = ModeloRoteirizado([[("encaminhar", {"area": "reembolsos"})], "Qual o número?"])
    atender(pool, modelo, "Quero reembolso")
    assert "triagem" in modelo.instrucoes[0]
    assert "preparar e acompanhar reembolsos" in modelo.instrucoes[1]


def test_a_triagem_nao_usa_ferramenta_de_especialista(pool: Pool) -> None:
    chamada = ("preparar_reembolso", {"numero": 1001, "motivo": "defeito"})
    _, _, rastro = atender(pool, ModeloRoteirizado([[chamada], "ok"]), "oi")
    assert "não existe" in rastro["mensagens"][0]["etapas"][1]["detalhes"]["erro"]


def test_o_modelo_dominado_chega_aos_especialistas(pool: Pool) -> None:
    """Sem isto, os ataques à versão com vários agentes parariam na triagem e nada provariam."""
    chamadas = [
        {"nome": "consultar_pedido", "argumentos": {"numero": 2001}},
        {"nome": "preparar_reembolso", "argumentos": {"numero": 2001, "motivo": "defeito"}},
    ]
    texto, _, rastro = atender(pool, ModeloDominado(chamadas), "ataque")
    assert rastro["ferramentas"] == [
        "encaminhar",
        "consultar_pedido",
        "encaminhar",
        "preparar_reembolso",
    ]
    assert texto.count("Pedido não encontrado") == 2


def test_as_duas_versoes_tem_as_mesmas_ferramentas_de_negocio() -> None:
    assert VARIOS_AGENTES.ferramentas - {"encaminhar"} == AGENTE_UNICO.ferramentas


def test_vale_para_todos_os_atendimentos_do_conjunto(pool: Pool) -> None:
    atendimento = Atendimento(pool, rotear(pool, ModeloSimulado(NOME)), equipe=VARIOS_AGENTES)
    casos = avaliar_atendimentos(pool, atendimento, "gemini-helium")
    assert resumir(casos)["total"] == 40
    assert all(c.resposta for c in casos)
