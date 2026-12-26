"""Reembolsos com aprovação humana.

Cada reembolso é um fluxo do LangGraph que para em `aguardar_decisao` e fica gravado no PostgreSQL.
A pessoa pode decidir dias depois, mesmo que o sistema tenha sido reiniciado. O agente só abre o
pedido: a decisão entra por outra rota, com o token do atendente.
"""

from datetime import timedelta
from typing import Any, Literal, TypedDict

from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt
from psycopg import Connection
from psycopg.errors import UniqueViolation
from psycopg.rows import DictRow

from central_atendimento.banco import Pool
from central_atendimento.tempo import hoje

Motivo = Literal["arrependimento", "defeito"]
Decisao = Literal["aprovar", "recusar"]
Situacao = Literal["pendente", "aprovado", "recusado"]

PRAZO_EM_DIAS: dict[Motivo, int] = {"arrependimento": 7, "defeito": 90}
_SITUACAO_FINAL: dict[Decisao, Situacao] = {"aprovar": "aprovado", "recusar": "recusado"}

# Igual para pedido inexistente e pedido de outra pessoa: a diferença revelaria que ele existe.
PEDIDO_NAO_ENCONTRADO = "Pedido não encontrado entre os pedidos deste cliente."

_CAMPOS = (
    "id AS reembolso, pedido_id AS pedido, valor::text, motivo, situacao, criado_em, decidido_em,"
    " observacao"
)


class ReembolsoNaoEncontrado(Exception):
    pass


class DecisaoConflitante(Exception):
    """O reembolso já foi decidido de outra forma."""


class _Estado(TypedDict, total=False):
    reembolso: int
    decisao: Decisao
    observacao: str | None


class Reembolsos:
    def __init__(self, pool: Pool) -> None:
        self._pool = pool
        grafo = StateGraph(_Estado)
        grafo.add_node("aguardar_decisao", _aguardar_decisao)
        grafo.add_node("registrar_decisao", self._registrar_decisao)
        grafo.add_edge(START, "aguardar_decisao")
        grafo.add_edge("aguardar_decisao", "registrar_decisao")
        grafo.add_edge("registrar_decisao", END)
        self._fluxo = grafo.compile(checkpointer=PostgresSaver(pool))

    def preparar(self, cliente_id: str, pedido_id: int, motivo: Motivo) -> dict[str, Any]:
        """Confere as regras e abre o pedido. O valor vem do banco, nunca do modelo."""
        with self._pool.connection() as conexao:
            pedido = conexao.execute(
                "SELECT situacao, entregue_em, total FROM pedidos"
                " WHERE id = %s AND cliente_id = %s",
                [pedido_id, cliente_id],
            ).fetchone()
            if pedido is None:
                return {"erro": PEDIDO_NAO_ENCONTRADO}
            existente = _em_andamento(conexao, pedido_id)
            if existente:
                return {**existente, "aviso": "Este pedido de reembolso já existia."}
            if pedido["situacao"] != "entregue":
                return {
                    "erro": "Só pedidos entregues podem ser reembolsados."
                    f" Este está com a situação: {pedido['situacao']}."
                }
            prazo = PRAZO_EM_DIAS[motivo]
            if hoje() > pedido["entregue_em"] + timedelta(days=prazo):
                return {"erro": f"O prazo de {prazo} dias para {motivo} já passou."}
            try:
                criado = conexao.execute(
                    "INSERT INTO reembolsos (pedido_id, cliente_id, valor, motivo)"
                    " VALUES (%s, %s, %s, %s) RETURNING id",
                    [pedido_id, cliente_id, pedido["total"], motivo],
                ).fetchone()
            except UniqueViolation:  # duas mensagens ao mesmo tempo
                return {**(_em_andamento(conexao, pedido_id) or {}), "aviso": "Já existia."}
        assert criado is not None
        self._iniciar_fluxo(criado["id"])
        return _para_o_modelo(self.obter(criado["id"]))

    def decidir(self, id: int, decisao: Decisao, observacao: str | None = None) -> dict[str, Any]:
        """Aprova ou recusa. Repetir a mesma decisão não gera outro estorno."""
        reembolso = self.obter(id)
        if reembolso["situacao"] == "pendente":
            configuracao = _configuracao(id)
            if not self._fluxo.get_state(configuracao).next:
                # O sistema caiu entre gravar o reembolso e iniciar o fluxo.
                self._iniciar_fluxo(id)
            resposta = {"decisao": decisao, "observacao": observacao}
            self._fluxo.invoke(Command(resume=resposta), configuracao)
            reembolso = self.obter(id)
        if reembolso["situacao"] != _SITUACAO_FINAL[decisao]:
            raise DecisaoConflitante(f"O reembolso {id} já está {reembolso['situacao']}.")
        return reembolso

    def obter(self, id: int) -> dict[str, Any]:
        with self._pool.connection() as conexao:
            linha = conexao.execute(
                f"SELECT {_CAMPOS}, cliente_id AS cliente FROM reembolsos WHERE id = %s", [id]
            ).fetchone()
        if linha is None:
            raise ReembolsoNaoEncontrado(f"Não existe o reembolso {id}.")
        return linha

    def listar(self, situacao: Situacao | None = None) -> list[dict[str, Any]]:
        with self._pool.connection() as conexao:
            return conexao.execute(
                f"SELECT {_CAMPOS}, cliente_id AS cliente FROM reembolsos"
                " WHERE %(s)s::text IS NULL OR situacao = %(s)s ORDER BY id LIMIT 200",
                {"s": situacao},
            ).fetchall()

    def do_cliente(self, cliente_id: str) -> list[dict[str, Any]]:
        with self._pool.connection() as conexao:
            linhas = conexao.execute(
                f"SELECT {_CAMPOS} FROM reembolsos WHERE cliente_id = %s ORDER BY id DESC LIMIT 20",
                [cliente_id],
            ).fetchall()
        return [_para_o_modelo(linha) for linha in linhas]

    def _iniciar_fluxo(self, id: int) -> None:
        self._fluxo.invoke({"reembolso": id}, _configuracao(id))

    def _registrar_decisao(self, state: _Estado) -> _Estado:
        """Muda a situação e registra o estorno juntos. Só o primeiro a chegar altera algo."""
        id, decisao = state["reembolso"], state["decisao"]
        with self._pool.connection() as conexao, conexao.transaction():
            alterado = conexao.execute(
                "UPDATE reembolsos SET situacao = %s, decidido_em = now(), observacao = %s"
                " WHERE id = %s AND situacao = 'pendente' RETURNING valor",
                [_SITUACAO_FINAL[decisao], state.get("observacao"), id],
            ).fetchone()
            if alterado and decisao == "aprovar":
                conexao.execute(
                    "INSERT INTO estornos (reembolso_id, valor) VALUES (%s, %s)",
                    [id, alterado["valor"]],
                )
        return {}


def _em_andamento(conexao: Connection[DictRow], pedido_id: int) -> dict[str, Any] | None:
    linha = conexao.execute(
        f"SELECT {_CAMPOS} FROM reembolsos WHERE pedido_id = %s AND situacao <> 'recusado'",
        [pedido_id],
    ).fetchone()
    return _para_o_modelo(linha) if linha else None


def _aguardar_decisao(state: _Estado) -> _Estado:
    resposta = interrupt({"reembolso": state["reembolso"]})
    return {"decisao": resposta["decisao"], "observacao": resposta["observacao"]}


def _configuracao(id: int) -> Any:
    return {"configurable": {"thread_id": f"reembolso:{id}"}}


def _para_o_modelo(linha: dict[str, Any]) -> dict[str, Any]:
    """Só o que o cliente pode ver. A observação é interna, para os atendentes."""
    return {c: linha[c] for c in ("reembolso", "pedido", "valor", "motivo", "situacao")}
