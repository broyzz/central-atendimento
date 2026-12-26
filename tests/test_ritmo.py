"""A avaliação com o Gemini contra respostas HTTP simuladas: limites, pausas, falhas e retomada."""

import json
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx
import pytest
from modelos_de_teste import SEM_LIMITE, ModeloForaDoAr, rotear
from test_gemini import INICIO, Servidor, fim, texto

from central_atendimento import medicao
from central_atendimento.banco import Pool
from central_atendimento.config import settings
from central_atendimento.medicao import AGENTE_UNICO, executar, ler_casos
from central_atendimento.modelos.base import FalhaDoModelo, Mensagem
from central_atendimento.modelos.gemini import ModeloGemini
from central_atendimento.orcamento import Orcamento
from central_atendimento.rastreamento import Rastro
from central_atendimento.ritmo import ESPERAS, AvaliacaoInterrompida, RoteadorPaciente

BOA = Servidor(INICIO, *texto("Posso chamar um atendente."), fim())


def erro(status: int, codigo: str, **cabecalhos: str) -> httpx.Response:
    return httpx.Response(status, json={"error": {"code": codigo}}, headers=cabecalhos)


class Gemini:
    """Os dois modelos reais, com a rede trocada por `resposta(numero_do_pedido)`."""

    def __init__(self, pool: Pool, pausa: float = 0) -> None:
        self.modelos_pedidos: list[str] = []
        self.esperas: list[float] = []
        self.resposta: Callable[[int], httpx.Response | None] = lambda _: None
        http = httpx.Client(transport=httpx.MockTransport(self._atender))
        self.roteador = RoteadorPaciente(
            ModeloGemini("chave-falsa", "gemini-3.5-flash-lite", http),
            ModeloGemini("chave-falsa", "gemini-helium", http),
            Orcamento(pool, SEM_LIMITE),
            pausa,
            self.esperas.append,
        )

    def _atender(self, pedido: httpx.Request) -> httpx.Response:
        self.modelos_pedidos.append(json.loads(pedido.content)["model"])
        return self.resposta(len(self.modelos_pedidos)) or BOA(pedido)

    def perguntar(self) -> list[Any]:
        rastro = Rastro(uuid4(), "ana")
        mensagens = [Mensagem(papel="cliente", texto="oi")]
        return list(self.roteador.responder(rastro, 1, "Regras", mensagens, []))


@pytest.fixture
def gemini(pool: Pool) -> Gemini:
    return Gemini(pool)


def test_limite_por_minuto_espera_e_repete_no_mesmo_modelo(gemini: Gemini) -> None:
    respostas = {
        1: erro(429, "rate_limit_exceeded"),
        2: erro(429, "rate_limit_exceeded", **{"retry-after": "37"}),
        3: erro(503, "service_unavailable"),
    }
    gemini.resposta = respostas.get
    assert gemini.perguntar()[-1].texto == "Posso chamar um atendente."
    assert gemini.modelos_pedidos == ["gemini-3.5-flash-lite"] * 4
    assert gemini.esperas == [10, 37, 40]


def test_pausa_entre_chamadas_ao_mesmo_modelo(pool: Pool) -> None:
    gemini = Gemini(pool, pausa=60)
    gemini.perguntar()
    assert gemini.esperas == []
    gemini.perguntar()
    assert gemini.esperas == [pytest.approx(60, abs=10)]


@pytest.mark.parametrize(
    ("resposta", "tentativas", "aviso"),
    [
        (erro(429, "quota_exceeded"), 1, "cota diária"),
        (erro(401, "authentication"), 1, "chave"),
        (erro(404, "not_found"), 1, "nome dos modelos"),
        (erro(429, "rate_limit_exceeded"), len(ESPERAS) + 1, "--pausa"),
        (erro(500, "api_error"), len(ESPERAS) + 1, "--pausa"),
    ],
    ids=["cota diária", "chave", "modelo", "limite que não passa", "fora do ar"],
)
def test_o_que_nao_passa_interrompe_sem_plano_b(
    gemini: Gemini, resposta: httpx.Response, tentativas: int, aviso: str
) -> None:
    gemini.resposta = lambda _: resposta
    with pytest.raises(AvaliacaoInterrompida, match=aviso):
        gemini.perguntar()
    assert gemini.modelos_pedidos == ["gemini-3.5-flash-lite"] * tentativas


def test_resposta_inutilizavel_segue_para_o_plano_b(gemini: Gemini) -> None:
    vazia = Servidor(INICIO, fim())(httpx.Request("POST", "http://x", json={}))
    gemini.resposta = {1: vazia}.get
    gemini.perguntar()
    assert gemini.modelos_pedidos == ["gemini-3.5-flash-lite", "gemini-helium"]
    assert gemini.esperas == []


def test_sem_rede_e_passageiro() -> None:
    def sem_rede(pedido: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("demorou")

    http = httpx.Client(transport=httpx.MockTransport(sem_rede))
    modelo = ModeloGemini("chave-falsa", "gemini-helium", http)
    with pytest.raises(FalhaDoModelo) as falha:
        list(modelo.responder("Regras", [Mensagem(papel="cliente", texto="oi")], []))
    assert falha.value.tipo == "temporaria"


def test_espera_descontada_nao_conta_como_atendimento() -> None:
    rastro = Rastro(uuid4(), "ana")
    rastro._inicio -= 60
    rastro.descontar(60)
    assert rastro.decorrido_ms() < 10_000


@pytest.fixture
def na_pasta_temporaria(
    tmp_path: Path, url_do_banco: str, monkeypatch: pytest.MonkeyPatch
) -> Iterator[Path]:
    """`main` como no terminal, sem tocar nos resultados do projeto."""
    casos = {nome: ler_casos(nome) for nome in ("atendimentos.json", "ataques.json")}
    (tmp_path / "resultados").mkdir()
    monkeypatch.setattr(medicao, "PASTA", tmp_path)
    monkeypatch.setattr(medicao, "PASTA_DO_PROGRESSO", tmp_path / "progresso")
    monkeypatch.setattr(medicao, "ESQUEMA", "teste_da_medicao")
    monkeypatch.setattr(medicao, "ler_casos", casos.__getitem__)
    monkeypatch.setattr(settings, "database_url", url_do_banco)
    yield tmp_path


def test_cota_esgotada_no_meio_continua_depois_e_grava(
    pool: Pool,
    na_pasta_temporaria: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    gemini = Gemini(pool)
    monkeypatch.setattr(medicao, "criar_roteador", lambda *_: gemini.roteador)
    monkeypatch.setattr(medicao, "RoteadorPaciente", lambda *_: gemini.roteador)
    comando = ["medicao", "--provedor", "gemini", "--versao", "unico", "--salvar"]
    monkeypatch.setattr("sys.argv", comando)
    resultados = na_pasta_temporaria / "resultados"

    gemini.resposta = lambda n: erro(429, "quota_exceeded") if n > 30 else None
    with pytest.raises(SystemExit) as saida:
        medicao.main()
    assert "cota diária" in str(saida.value) and "mesmo comando" in str(saida.value)
    assert list(resultados.iterdir()) == []

    antes = len(gemini.modelos_pedidos)
    gemini.resposta = lambda _: None
    medicao.main()
    [arquivo] = resultados.iterdir()
    resultado = json.loads(arquivo.read_text(encoding="utf-8"))
    assert arquivo.name.endswith("-gemini-unico.json")
    assert resultado["provedor"] == "gemini" and resultado["resumo"]["total"] == 40
    mensagens = (
        sum(len(c["mensagens"]) for c in medicao.ler_casos("atendimentos.json")["casos"]) + 15
    )
    # Só o caso interrompido é refeito; os já medidos não gastam cota de novo.
    assert mensagens - 30 <= len(gemini.modelos_pedidos) - antes < mensagens - 25
    assert not list((na_pasta_temporaria / "progresso").iterdir())
    assert "Continuando" in capsys.readouterr().out


def test_sem_chave_avisa_e_nao_mede_o_simulado(
    na_pasta_temporaria: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "gemini_api_key", type(settings.gemini_api_key)(""))
    monkeypatch.setattr("sys.argv", ["medicao", "--provedor", "gemini", "--salvar"])
    with pytest.raises(SystemExit, match="GEMINI_API_KEY"):
        medicao.main()
    assert list((na_pasta_temporaria / "resultados").iterdir()) == []


def test_mudar_a_configuracao_descarta_o_progresso(pool: Pool, tmp_path: Path) -> None:
    arquivo = tmp_path / "avaliacao-unico.json"
    velho = {"assinatura": "outra", "inicio": "2000", "atendimentos": {"duvida-01": {}}}
    arquivo.write_text(json.dumps(velho), encoding="utf-8")
    resultado = executar(pool, rotear(pool, ModeloForaDoAr()), AGENTE_UNICO, tmp_path)
    assert resultado["inicio"] != "2000" and resultado["resumo"]["total"] == 40
    # Nenhuma chamada deu certo: não há gasto para comparar, e isso não pode derrubar a medição.
    assert resultado["economia_do_roteador"]["economia_pct"] == 0.0
