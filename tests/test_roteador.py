import logging
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from typing import Any
from uuid import UUID, uuid4

import pytest
import redis
from modelos_de_teste import ModeloForaDoAr, ModeloRoteirizado, rotear

from central_atendimento.acesso import Cliente
from central_atendimento.agente import RESPOSTA_FALHA, RESPOSTA_ORCAMENTO
from central_atendimento.atendimento import Atendimento
from central_atendimento.banco import Pool
from central_atendimento.cache import CacheDeRespostas
from central_atendimento.modelos.simulado import ModeloSimulado
from central_atendimento.orcamento import Orcamento, OrcamentoEsgotado
from central_atendimento.rastreamento import ler_rastros
from central_atendimento.transmissao import juntar_texto

ANA = Cliente("ana", "Ana Souza")
DIEGO = Cliente("diego", "Diego Rocha")
BARATO = "simulado:gemini-3.5-flash-lite"
FORTE = "simulado:gemini-helium"
PERGUNTA = "Qual o prazo para trocar?"


def atender(
    atendimento: Atendimento, texto: str, conversa: UUID | None = None, cliente: Cliente = ANA
) -> tuple[str, dict[str, Any]]:
    conversa = conversa or uuid4()
    atendimento.memoria.ocupar(cliente.id, conversa)
    eventos = list(atendimento.atender(cliente, conversa, texto))
    rastro = ler_rastros(atendimento._pool, conversa)["mensagens"][-1]
    return juntar_texto(eventos), {**rastro, "fontes": eventos[-1]["fontes"]}


def etapas(rastro: dict[str, Any], tipo: str) -> list[dict[str, Any]]:
    return [e for e in rastro["etapas"] if e["tipo"] == tipo]


# Roteamento


def test_primeiro_modelo_fora_do_ar_o_segundo_responde_e_a_troca_fica_registrada(
    pool: Pool,
) -> None:
    roteador = rotear(pool, ModeloForaDoAr(BARATO), ModeloSimulado(FORTE))
    texto, rastro = atender(Atendimento(pool, roteador), PERGUNTA)
    assert "30 dias" in texto
    troca = etapas(rastro, "troca")[0]["detalhes"]
    assert troca == {"de": BARATO, "para": FORTE, "motivo": "indisponível"}
    assert {e["nome"] for e in etapas(rastro, "modelo")} == {FORTE}


def test_falha_no_meio_do_texto_descarta_o_que_ja_foi_enviado(pool: Pool) -> None:
    quebrado = ModeloForaDoAr(BARATO, antes_de_falhar="O prazo é de 90")
    roteador = rotear(pool, quebrado, ModeloRoteirizado(["São 30 dias."], FORTE))
    texto, _ = atender(Atendimento(pool, roteador), PERGUNTA)
    assert texto == "São 30 dias."


def test_dois_modelos_fora_do_ar(pool: Pool) -> None:
    roteador = rotear(pool, ModeloForaDoAr(BARATO), ModeloForaDoAr(FORTE))
    texto, rastro = atender(Atendimento(pool, roteador), PERGUNTA)
    assert texto == RESPOSTA_FALHA
    assert rastro["situacao"] == "falha"


@pytest.mark.parametrize(
    ("pergunta", "roteiro", "motivos"),
    [
        ("Oi", ["Olá!"], ["padrão"]),
        ("Oi " * 200, ["Olá!"], ["mensagem longa"]),
        ("Oi", [[("listar_pedidos", {"x": 1})], "ok"], ["padrão", "ferramenta usada de forma"]),
        ("Oi", [[("listar_pedidos", {})]] * 4 + ["ok"], ["padrão"] * 4 + ["muitos passos"]),
    ],
)
def test_escolha_do_modelo(
    pool: Pool, pergunta: str, roteiro: list[Any], motivos: list[str]
) -> None:
    itens = iter(roteiro)
    roteador = rotear(pool, ModeloRoteirizado(itens, BARATO), ModeloRoteirizado(itens, FORTE))
    _, rastro = atender(Atendimento(pool, roteador), pergunta)
    usados = etapas(rastro, "modelo")
    assert len(usados) == len(motivos)
    for etapa, motivo in zip(usados, motivos, strict=True):
        assert etapa["detalhes"]["escolha"].startswith(motivo)
        assert etapa["nome"] == (BARATO if motivo == "padrão" else FORTE)


# Orçamento


def test_limite_atingido_avisa_e_nao_chama_o_modelo(pool: Pool) -> None:
    modelo = ModeloRoteirizado(["não deveria aparecer"], BARATO)
    texto, rastro = atender(Atendimento(pool, rotear(pool, modelo, limite=0.0)), PERGUNTA)
    assert texto == RESPOSTA_ORCAMENTO
    assert modelo.recebidas == []
    assert rastro["situacao"] == "orcamento_esgotado"


def test_o_gasto_de_um_cliente_nao_afeta_outro(pool: Pool) -> None:
    orcamento = Orcamento(pool, 0.01)
    orcamento.reservar("ana", 0.01)
    with pytest.raises(OrcamentoEsgotado):
        orcamento.reservar("ana", 0.001)
    orcamento.reservar("diego", 0.01)


def test_o_gasto_registrado_e_o_custo_real(pool: Pool) -> None:
    roteador = rotear(pool, ModeloSimulado(BARATO))
    _, rastro = atender(Atendimento(pool, roteador), PERGUNTA)
    assert roteador.orcamento.gasto_hoje("ana") == pytest.approx(rastro["custo_usd"])


def test_falha_devolve_a_reserva(pool: Pool) -> None:
    roteador = rotear(pool, ModeloForaDoAr(BARATO))
    atender(Atendimento(pool, roteador), PERGUNTA)
    assert roteador.orcamento.gasto_hoje("ana") == pytest.approx(0)


def test_reservas_simultaneas_nao_passam_do_limite(pool: Pool) -> None:
    orcamento = Orcamento(pool, 0.05)

    def tentar(_: int) -> bool:
        try:
            orcamento.reservar("ana", 0.01)
            return True
        except OrcamentoEsgotado:
            return False

    with ThreadPoolExecutor(8) as executor:
        aceitas = sum(executor.map(tentar, range(20)))
    # Com ponto flutuante, a quinta reserva pode somar um pouco mais que 0,05 e ser recusada.
    assert aceitas in (4, 5)
    assert orcamento.gasto_hoje("ana") <= 0.05


# Cache


@pytest.fixture
def com_cache(pool: Pool, url_do_redis: str) -> Iterator[Atendimento]:
    cliente = redis.Redis.from_url(url_do_redis, decode_responses=True)
    cliente.flushdb()
    cache = CacheDeRespostas(cliente, pool, "teste")
    yield Atendimento(pool, rotear(pool, ModeloSimulado(BARATO)), cache)
    cliente.close()


def test_pergunta_repetida_sobre_politica_vem_do_cache(com_cache: Atendimento) -> None:
    primeira, _ = atender(com_cache, PERGUNTA)
    segunda, rastro = atender(com_cache, "qual o prazo para TROCAR", cliente=DIEGO)
    assert segunda == primeira
    assert rastro["fontes"] == ["troca"]
    assert [e["tipo"] for e in rastro["etapas"]] == ["cache"]
    assert rastro["custo_usd"] == 0


@pytest.mark.parametrize(
    "pergunta",
    [
        "Como está o pedido 1001?",
        "Quais são os meus pedidos?",
        "Meu nome é João, qual o prazo para trocar?",
        "Qual o prazo para trocar o pedido 1001?",
        "Moro na rua das Flores, quanto custa o frete?",
        "Meu e-mail é ana@exemplo.test, como faço para trocar?",
        "Quero reembolso",
    ],
)
def test_nada_pessoal_vai_para_o_cache(com_cache: Atendimento, pergunta: str) -> None:
    atender(com_cache, pergunta)
    assert com_cache._cache is not None
    assert com_cache._cache._redis.keys("*") == []


def test_conversa_em_andamento_ou_com_memoria_nao_usa_o_cache(com_cache: Atendimento) -> None:
    conversa = uuid4()
    atender(com_cache, PERGUNTA, conversa)
    _, na_mesma = atender(com_cache, PERGUNTA, conversa)
    _, com_resumo = atender(com_cache, PERGUNTA)
    for rastro in (na_mesma, com_resumo):
        assert not etapas(rastro, "cache")


def test_redis_fora_do_ar_nao_atrapalha(pool: Pool, caplog: pytest.LogCaptureFixture) -> None:
    fora = redis.Redis(port=1, socket_connect_timeout=0.1, decode_responses=True)
    roteador = rotear(pool, ModeloSimulado(BARATO))
    atendimento = Atendimento(pool, roteador, CacheDeRespostas(fora, pool, "teste"))
    with caplog.at_level(logging.WARNING):
        texto, _ = atender(atendimento, PERGUNTA)
    assert "30 dias" in texto
    assert "Cache indisponível" in caplog.text
