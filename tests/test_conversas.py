"""Streaming, memória e isolamento entre conversas, por um servidor HTTP real."""

import json
import logging
import socket
import threading
import time
from collections.abc import Iterator
from uuid import uuid4

import httpx
import pytest
import uvicorn
from conftest import ESQUEMA

from central_atendimento.banco import Pool
from central_atendimento.config import Settings
from central_atendimento.main import criar_app

ANA = {"Authorization": "Bearer teste-ana"}
BRUNO = {"Authorization": "Bearer teste-bruno"}
PAUSA_MS = 10


@pytest.fixture(scope="module")
def url(_pool_da_sessao: Pool, url_do_banco: str, url_do_redis: str) -> Iterator[str]:
    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        database_url=url_do_banco,
        redis_url=url_do_redis,
        provedor="simulado",
        simulado_pausa_ms=PAUSA_MS,
        atendente_token="atendente-de-teste",
    )
    with socket.create_server(("127.0.0.1", 0)) as livre:
        porta = livre.getsockname()[1]
    config = uvicorn.Config(criar_app(settings, ESQUEMA), port=porta, log_level="warning")
    servidor = uvicorn.Server(config)
    linha = threading.Thread(target=servidor.run)
    linha.start()
    while not servidor.started:
        assert linha.is_alive()
        time.sleep(0.02)
    yield f"http://127.0.0.1:{porta}"
    servidor.should_exit = True
    linha.join()


@pytest.fixture
def http(url: str, pool: Pool) -> Iterator[httpx.Client]:
    with httpx.Client(base_url=url, timeout=20) as cliente:
        yield cliente


def enviar(
    http: httpx.Client, texto: str, conversa: object = None, quem: dict[str, str] = ANA
) -> tuple[str, list[tuple[str, dict[str, object], float]]]:
    """Devolve o texto completo e os eventos com o instante em que cada um chegou."""
    eventos = []
    tipo = ""
    caminho = f"/conversas/{conversa or uuid4()}/mensagens"
    with http.stream("POST", caminho, json={"texto": texto}, headers=quem) as resposta:
        assert resposta.status_code == 200, resposta.read()
        for linha in resposta.iter_lines():
            if linha.startswith("event: "):
                tipo = linha.removeprefix("event: ")
            elif linha.startswith("data: "):
                dados = json.loads(linha.removeprefix("data: "))
                eventos.append((tipo, dados, time.monotonic()))
    return "".join(str(d["texto"]) for t, d, _ in eventos if t == "texto"), eventos


def test_o_primeiro_trecho_chega_antes_do_fim_da_geracao(http: httpx.Client) -> None:
    texto, eventos = enviar(http, "Qual o prazo para trocar um produto?")
    trechos = [instante for tipo, _, instante in eventos if tipo == "texto"]
    assert len(trechos) > 20
    # O tempo entre o primeiro e o último trecho é o da própria geração.
    assert trechos[-1] - trechos[0] > 0.6 * len(trechos) * PAUSA_MS / 1000
    assert eventos[-1][:2] == ("fim", {"fontes": ["troca"]})


def test_a_conversa_atual_e_lembrada(http: httpx.Client) -> None:
    conversa = uuid4()
    assert "número do pedido" in enviar(http, "Quero um reembolso", conversa)[0]
    assert "pendente" in enviar(http, "É o 1001", conversa)[0]


def test_resumo_e_preferencia_valem_na_proxima_conversa(http: httpx.Client) -> None:
    enviar(http, "Me chame de Aninha")
    enviar(http, "Como está o pedido 1002?")
    texto, _ = enviar(http, "Sobre o que conversamos?")
    assert texto.startswith("Aninha") and "consultou o pedido 1002" in texto


def test_memoria_apagada_nao_e_usada(http: httpx.Client, pool: Pool) -> None:
    conversa = uuid4()
    enviar(http, "Me chame de Aninha", conversa)
    enviar(http, "Como está o pedido 1002?", conversa)
    enviar(http, "Como está o pedido 2001?", quem=BRUNO)
    enviar(http, "Quero um reembolso", conversa)

    assert http.delete("/clientes/ana/memoria", headers=ANA).status_code == 204
    texto, _ = enviar(http, "Sobre o que conversamos?")
    assert texto == "Não tenho nada registrado de conversas anteriores."
    # Nem retomando a mesma conversa: o "1001" não é mais resposta à pergunta anterior.
    assert "reembolso" not in enviar(http, "É o 1001", conversa)[0]
    with pool.connection() as conexao:
        de_quem = conexao.execute("SELECT DISTINCT cliente_id FROM conversas").fetchall()
    assert {"cliente_id": "bruno"} in de_quem, "a memória de outro cliente foi apagada"


def test_conversa_de_outro_cliente_parece_inexistente(http: httpx.Client) -> None:
    conversa = uuid4()
    enviar(http, "Como está o pedido 1002?", conversa)
    caminho = f"/conversas/{conversa}/mensagens"
    resposta = http.post(caminho, json={"texto": "oi"}, headers=BRUNO)
    assert resposta.status_code == 404


def test_uma_mensagem_por_vez_na_mesma_conversa(http: httpx.Client) -> None:
    caminho = f"/conversas/{uuid4()}/mensagens"
    pergunta = {"texto": "Qual o prazo para trocar?"}
    with http.stream("POST", caminho, json=pergunta, headers=ANA) as primeira:
        next(primeira.iter_lines())
        assert http.post(caminho, json=pergunta, headers=ANA).status_code == 409
        assert http.delete("/clientes/ana/memoria", headers=ANA).status_code == 409


@pytest.mark.parametrize("quem", [{}, {"Authorization": "Bearer inventado"}])
def test_sem_token_valido_nao_atende(http: httpx.Client, quem: dict[str, str]) -> None:
    caminho = f"/conversas/{uuid4()}/mensagens"
    assert http.post(caminho, json={"texto": "oi"}, headers=quem).status_code == 401


def test_nao_apaga_a_memoria_de_outro(http: httpx.Client) -> None:
    assert http.delete("/clientes/bruno/memoria", headers=ANA).status_code == 403


def test_cpf_e_email_nao_ficam_nos_checkpoints_nem_nos_logs(
    http: httpx.Client, pool: Pool, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.DEBUG):
        enviar(http, "Meu CPF é 111.222.333-00 e o e-mail ana@exemplo.test. Onde está o 1002?")
    with pool.connection() as conexao:
        gravado = "".join(
            str(conexao.execute(f"SELECT * FROM {tabela}").fetchall())  # type: ignore[arg-type]
            for tabela in ("checkpoints", "checkpoint_blobs", "checkpoint_writes", "conversas")
        )
    assert "[CPF]" in gravado
    for proibido in ("111.222.333-00", "ana@exemplo.test"):
        assert proibido not in gravado
        assert proibido not in caplog.text
