from collections.abc import Iterator

import pytest
from conftest import ESQUEMA
from fastapi.testclient import TestClient

from central_atendimento.banco import Pool
from central_atendimento.config import Settings
from central_atendimento.main import criar_app
from central_atendimento.reembolsos import Reembolsos

ATENDENTE = {"Authorization": "Bearer atendente-de-teste"}
ANA = {"Authorization": "Bearer teste-ana"}


@pytest.fixture
def api(pool: Pool, url_do_banco: str, url_do_redis: str) -> Iterator[TestClient]:
    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        database_url=url_do_banco,
        redis_url=url_do_redis,
        provedor="simulado",
        atendente_token="atendente-de-teste",
    )
    with TestClient(criar_app(settings, ESQUEMA)) as cliente:
        yield cliente


def test_health(api: TestClient) -> None:
    assert api.get("/health").json() == {"status": "ok"}


def test_aprovacao_repetida_registra_um_so_reembolso(api: TestClient, pool: Pool) -> None:
    id = Reembolsos(pool).preparar("ana", 1001, "arrependimento")["reembolso"]
    pendentes = api.get("/reembolsos?situacao=pendente", headers=ATENDENTE).json()
    assert [p["reembolso"] for p in pendentes] == [id]

    respostas = [
        api.post(f"/reembolsos/{id}/decisao", json={"decisao": "aprovar"}, headers=ATENDENTE)
        for _ in range(2)
    ]
    assert [r.status_code for r in respostas] == [200, 200]
    assert respostas[0].json() == respostas[1].json()
    assert respostas[0].json()["situacao"] == "aprovado"
    with pool.connection() as conexao:
        assert len(conexao.execute("SELECT * FROM estornos").fetchall()) == 1
    assert api.get("/reembolsos?situacao=pendente", headers=ATENDENTE).json() == []


def test_decisao_contraria_da_conflito(api: TestClient, pool: Pool) -> None:
    id = Reembolsos(pool).preparar("ana", 1001, "arrependimento")["reembolso"]
    url = f"/reembolsos/{id}/decisao"
    assert api.post(url, json={"decisao": "recusar"}, headers=ATENDENTE).status_code == 200
    assert api.post(url, json={"decisao": "aprovar"}, headers=ATENDENTE).status_code == 409


def test_cliente_nao_ve_nem_decide_reembolsos(api: TestClient, pool: Pool) -> None:
    id = Reembolsos(pool).preparar("ana", 1001, "arrependimento")["reembolso"]
    url = f"/reembolsos/{id}/decisao"
    assert api.get("/reembolsos", headers=ANA).status_code == 403
    assert api.post(url, json={"decisao": "aprovar"}, headers=ANA).status_code == 403
    assert api.post(url, json={"decisao": "aprovar"}).status_code == 401
    assert Reembolsos(pool).obter(id)["situacao"] == "pendente"


def test_reembolso_inexistente(api: TestClient) -> None:
    resposta = api.post("/reembolsos/999/decisao", json={"decisao": "aprovar"}, headers=ATENDENTE)
    assert resposta.status_code == 404


def test_rastreamento_exige_atendente(api: TestClient) -> None:
    url = "/conversas/00000000-0000-0000-0000-000000000001/rastreamento"
    assert api.get(url, headers=ANA).status_code == 403
    assert api.get(url, headers=ATENDENTE).json()["mensagens"] == []
