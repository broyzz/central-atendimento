"""Limite de gasto diário por cliente.

O valor máximo da chamada é reservado antes e corrigido depois. Assim, várias conversas do mesmo
cliente ao mesmo tempo não passam do limite juntas.
"""

from dataclasses import dataclass
from datetime import date

from central_atendimento.banco import Pool
from central_atendimento.tempo import hoje


class OrcamentoEsgotado(Exception):
    pass


@dataclass(frozen=True)
class Reserva:
    cliente_id: str
    dia: date
    usd: float


class Orcamento:
    def __init__(self, pool: Pool, limite_usd: float) -> None:
        self._pool = pool
        self._limite = limite_usd

    def reservar(self, cliente_id: str, usd: float) -> Reserva:
        reserva = Reserva(cliente_id, hoje(), usd)
        with self._pool.connection() as conexao:
            # Conferir e somar no mesmo comando evita que duas chamadas usem o mesmo saldo.
            aceita = conexao.execute(
                "INSERT INTO gastos (cliente_id, dia, usd)"
                " SELECT %(cliente)s, %(dia)s, %(usd)s WHERE %(usd)s <= %(limite)s"
                " ON CONFLICT (cliente_id, dia) DO UPDATE SET usd = gastos.usd + excluded.usd"
                " WHERE gastos.usd + excluded.usd <= %(limite)s RETURNING usd",
                {"cliente": cliente_id, "dia": reserva.dia, "usd": usd, "limite": self._limite},
            ).fetchone()
        if aceita is None:
            raise OrcamentoEsgotado
        return reserva

    def acertar(self, reserva: Reserva, custo_usd: float) -> None:
        """Troca o valor reservado pelo custo real."""
        with self._pool.connection() as conexao:
            conexao.execute(
                "UPDATE gastos SET usd = greatest(usd + %s, 0) WHERE cliente_id = %s AND dia = %s",
                [custo_usd - reserva.usd, reserva.cliente_id, reserva.dia],
            )

    def gasto_hoje(self, cliente_id: str) -> float:
        with self._pool.connection() as conexao:
            linha = conexao.execute(
                "SELECT usd FROM gastos WHERE cliente_id = %s AND dia = %s", [cliente_id, hoje()]
            ).fetchone()
        return linha["usd"] if linha else 0.0
