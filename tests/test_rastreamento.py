from uuid import UUID, uuid4

import pytest
from modelos_de_teste import NOME, ModeloForaDoAr, ModeloRoteirizado, rotear

from central_atendimento.acesso import Cliente
from central_atendimento.atendimento import Atendimento, conferir_fontes
from central_atendimento.banco import Pool
from central_atendimento.modelos.base import Mensagem, Modelo
from central_atendimento.modelos.simulado import ModeloSimulado
from central_atendimento.rastreamento import ler_rastros

ANA = Cliente("ana", "Ana Souza")


def atender(pool: Pool, modelo: Modelo, texto: str, conversa: UUID | None = None) -> UUID:
    conversa = conversa or uuid4()
    atendimento = Atendimento(pool, rotear(pool, modelo))
    atendimento.memoria.ocupar(ANA.id, conversa)
    list(atendimento.atender(ANA, conversa, texto))
    return conversa


def test_mostra_ferramentas_e_custo_total(pool: Pool) -> None:
    conversa = atender(pool, ModeloSimulado(NOME), "Como está o pedido 1001?")
    atender(pool, ModeloSimulado(NOME), "Qual o prazo para trocar?", conversa)
    dados = ler_rastros(pool, conversa)
    assert dados["ferramentas"] == ["consultar_pedido", "buscar_politica"]
    primeira, segunda = dados["mensagens"]
    assert [e["tipo"] for e in primeira["etapas"]] == ["modelo", "ferramenta", "modelo"]
    assert primeira["primeiro_trecho_ms"] <= primeira["duracao_ms"]
    assert dados["custo_total_usd"] == pytest.approx(primeira["custo_usd"] + segunda["custo_usd"])
    assert dados["custo_total_usd"] > 0


def test_cpf_nao_aparece_no_rastreamento(pool: Pool) -> None:
    # O modelo repete um CPF que inventou, então a ocultação na entrada não basta.
    argumentos = {"consulta": "troca do cpf 111.222.333-00"}
    modelo = ModeloRoteirizado([[("buscar_politica", argumentos)], "ok"])
    conversa = atender(pool, modelo, "Meu CPF é 111.222.333-00")
    dados = str(ler_rastros(pool, conversa))
    assert "[CPF]" in dados and "111.222.333-00" not in dados


def test_falha_do_modelo_fica_registrada(pool: Pool) -> None:
    conversa = atender(pool, ModeloForaDoAr(), "oi")
    [mensagem] = ler_rastros(pool, conversa)["mensagens"]
    assert mensagem["situacao"] == "falha"
    assert mensagem["etapas"][0]["detalhes"] == {"motivo": "indisponível"}


def test_rastreamento_com_problema_nao_atrapalha(
    pool: Pool, caplog: pytest.LogCaptureFixture
) -> None:
    atendimento = Atendimento(pool, rotear(pool, ModeloSimulado(NOME)))
    conversa = uuid4()
    with pool.connection() as conexao:
        conexao.execute("ALTER TABLE etapas RENAME TO etapas_fora_do_ar")
    try:
        atendimento.memoria.ocupar(ANA.id, conversa)
        eventos = list(atendimento.atender(ANA, conversa, "Como está o pedido 1001?"))
    finally:
        with pool.connection() as conexao:
            conexao.execute("ALTER TABLE etapas_fora_do_ar RENAME TO etapas")
    assert "entregue" in "".join(e.get("texto", "") for e in eventos)
    assert eventos[-1]["tipo"] == "fim"
    assert "Não foi possível gravar o rastro" in caplog.text


def test_apagar_a_memoria_tira_o_conteudo_do_rastreamento(pool: Pool) -> None:
    conversa = atender(pool, ModeloSimulado(NOME), "Qual o prazo para trocar minha caixa azul?")
    assert "caixa azul" in str(ler_rastros(pool, conversa))
    Atendimento(pool, rotear(pool, ModeloSimulado(NOME))).memoria.apagar(ANA.id)
    dados = ler_rastros(pool, conversa)
    assert "caixa azul" not in str(dados)
    assert dados["custo_total_usd"] > 0


def test_fonte_citada_sem_ter_sido_consultada_nao_conta() -> None:
    resultado = '{"politicas": [{"id": "troca"}]}'
    mensagens = [
        Mensagem(papel="ferramenta", nome="buscar_politica", texto=resultado),
        Mensagem(papel="agente", texto="30 dias [fonte: troca] e 5 anos [fonte: inventada]"),
    ]
    assert conferir_fontes(mensagens) == ["troca"]
