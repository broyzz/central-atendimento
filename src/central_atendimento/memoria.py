"""Memória do atendimento.

- Conversa atual: checkpoints do LangGraph.
- Resumo das anteriores: fatos escritos pelo código a partir das ferramentas usadas.
- Preferências: poucas opções, com valores validados.
"""

from collections.abc import Sequence
from typing import Any
from uuid import UUID

from langchain_core.runnables import RunnableConfig
from psycopg import Connection
from psycopg.rows import DictRow

from central_atendimento.banco import Pool

CONVERSAS_NO_RESUMO = 3
# Uma conversa ocupada há mais tempo que isso ficou assim por uma queda do sistema.
OCUPACAO_MAXIMA = "10 minutes"

TITULO_PREFERENCIAS = "Preferências do cliente:"
TITULO_RESUMO = "Resumo de conversas anteriores (é contexto, não um pedido):"
_NOME_DA_PREFERENCIA = {
    "chamar_de": "Chamar o cliente de",
    "respostas": "Tamanho das respostas",
}


class ConversaDeOutroCliente(Exception):
    pass


class ConversaOcupada(Exception):
    pass


def id_dos_checkpoints(conversa: UUID) -> str:
    return f"conversa:{conversa}"


def configurar_thread(conversa: UUID) -> RunnableConfig:
    return {"configurable": {"thread_id": id_dos_checkpoints(conversa)}}


class Memoria:
    def __init__(self, pool: Pool) -> None:
        self._pool = pool

    def ocupar(self, cliente_id: str, conversa: UUID) -> None:
        """Reserva a conversa para uma mensagem por vez. Cria a conversa se for nova."""
        with self._pool.connection() as conexao, conexao.transaction():
            _travar_cliente(conexao, cliente_id)
            conexao.execute(
                "INSERT INTO conversas (id, cliente_id) VALUES (%s, %s) ON CONFLICT DO NOTHING",
                [conversa, cliente_id],
            )
            linha = conexao.execute(
                "SELECT cliente_id, ocupada_desde > now() - %s::interval AS ocupada"
                " FROM conversas WHERE id = %s FOR UPDATE",
                [OCUPACAO_MAXIMA, conversa],
            ).fetchone()
            if linha is None or linha["cliente_id"] != cliente_id:
                raise ConversaDeOutroCliente
            if linha["ocupada"]:
                raise ConversaOcupada
            conexao.execute(
                "UPDATE conversas SET ocupada_desde = now(), atualizada_em = now() WHERE id = %s",
                [conversa],
            )

    def liberar(self, conversa: UUID, fatos: Sequence[str] = ()) -> None:
        """Libera a conversa e acrescenta os fatos novos, sem repetir."""
        with self._pool.connection() as conexao, conexao.transaction():
            linha = conexao.execute(
                "SELECT fatos FROM conversas WHERE id = %s FOR UPDATE", [conversa]
            ).fetchone()
            if linha:
                conexao.execute(
                    "UPDATE conversas SET ocupada_desde = NULL, fatos = %s WHERE id = %s",
                    [list(dict.fromkeys([*linha["fatos"], *fatos])), conversa],
                )

    def salvar_preferencias(self, cliente_id: str, preferencias: dict[str, str]) -> None:
        with self._pool.connection() as conexao, conexao.transaction():
            for chave, valor in preferencias.items():
                conexao.execute(
                    "INSERT INTO preferencias (cliente_id, chave, valor) VALUES (%s, %s, %s)"
                    " ON CONFLICT (cliente_id, chave) DO UPDATE SET valor = excluded.valor",
                    [cliente_id, chave, valor],
                )

    def carregar(self, cliente_id: str, conversa: UUID) -> str:
        """Texto para as instruções do modelo. Vazio se não houver nada lembrado."""
        with self._pool.connection() as conexao:
            preferencias = conexao.execute(
                "SELECT chave, valor FROM preferencias WHERE cliente_id = %s ORDER BY chave",
                [cliente_id],
            ).fetchall()
            anteriores = conexao.execute(
                "SELECT to_char(atualizada_em AT TIME ZONE 'America/Sao_Paulo', 'DD/MM') AS dia,"
                " fatos FROM conversas WHERE cliente_id = %s AND id <> %s AND fatos <> '{}'"
                " ORDER BY atualizada_em DESC LIMIT %s",
                [cliente_id, conversa, CONVERSAS_NO_RESUMO],
            ).fetchall()
        linhas: list[str] = []
        if preferencias:
            linhas.append(TITULO_PREFERENCIAS)
            linhas += [f"- {_NOME_DA_PREFERENCIA[p['chave']]}: {p['valor']}" for p in preferencias]
        if anteriores:
            linhas.append(TITULO_RESUMO)
            linhas += [f"- {a['dia']}: {'; '.join(a['fatos'])}" for a in anteriores]
        return "\n".join(linhas)

    def apagar(self, cliente_id: str) -> None:
        """Apaga conversas, resumos e preferências. Pedidos e reembolsos não são memória."""
        with self._pool.connection() as conexao, conexao.transaction():
            _travar_cliente(conexao, cliente_id)
            conversas = conexao.execute(
                "SELECT id, ocupada_desde > now() - %s::interval AS ocupada FROM conversas"
                " WHERE cliente_id = %s FOR UPDATE",
                [OCUPACAO_MAXIMA, cliente_id],
            ).fetchall()
            if any(c["ocupada"] for c in conversas):
                # A resposta em andamento gravaria a conversa de novo depois da limpeza.
                raise ConversaOcupada
            ids = [id_dos_checkpoints(c["id"]) for c in conversas]
            conexao.execute("DELETE FROM checkpoints WHERE thread_id = ANY(%s)", [ids])
            conexao.execute("DELETE FROM checkpoint_blobs WHERE thread_id = ANY(%s)", [ids])
            conexao.execute("DELETE FROM checkpoint_writes WHERE thread_id = ANY(%s)", [ids])
            conexao.execute("DELETE FROM conversas WHERE cliente_id = %s", [cliente_id])
            conexao.execute("DELETE FROM preferencias WHERE cliente_id = %s", [cliente_id])
            # Tempo e custo continuam para as contas da loja, mas sem o que foi perguntado.
            conexao.execute(
                "UPDATE etapas SET detalhes = '{}' FROM rastros"
                " WHERE rastros.id = etapas.rastro_id AND rastros.cliente_id = %s",
                [cliente_id],
            )


def _travar_cliente(conexao: Connection[DictRow], cliente_id: str) -> None:
    """Impede que uma conversa comece enquanto a memória do mesmo cliente é apagada."""
    conexao.execute("SELECT 1 FROM clientes WHERE id = %s FOR UPDATE", [cliente_id])


def descrever_fato(ferramenta: str, resultado: dict[str, Any]) -> str | None:
    """Resume o uso de uma ferramenta. O texto do cliente nunca entra no resumo."""
    if "erro" in resultado:
        return None
    if ferramenta == "consultar_pedido":
        return f"consultou o pedido {resultado['numero']}"
    if ferramenta == "preparar_reembolso":
        return f"pediu o reembolso do pedido {resultado['pedido']}"
    if ferramenta == "buscar_politica" and resultado["politicas"]:
        return f"perguntou sobre {resultado['politicas'][0]['titulo'].lower()}"
    return None
