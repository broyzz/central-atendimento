"""Rastreamento: etapas, ferramentas, tempo e custo de cada mensagem atendida.

As etapas ficam na memória e são gravadas juntas no fim. Se a gravação falhar, o cliente já recebeu
a resposta e o erro só aparece no log.
"""

import json
import logging
import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from psycopg.types.json import Jsonb

from central_atendimento.banco import Pool
from central_atendimento.privacidade import ocultar_dados_pessoais
from central_atendimento.tempo import agora

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Etapa:
    tipo: str
    nome: str
    duracao_ms: int = 0
    tokens_entrada: int = 0
    tokens_saida: int = 0
    custo_usd: float = 0.0
    detalhes: dict[str, Any] = field(default_factory=dict)


@dataclass
class Rastro:
    conversa: UUID
    cliente_id: str
    versao: str = "unico"
    situacao: str = "concluida"
    primeiro_trecho_ms: int | None = None
    id: UUID = field(default_factory=uuid4)
    iniciado_em: datetime = field(default_factory=agora)
    etapas: list[Etapa] = field(default_factory=list)
    _inicio: float = field(default_factory=time.perf_counter)

    def decorrido_ms(self) -> int:
        return round((time.perf_counter() - self._inicio) * 1000)

    def descontar(self, segundos: float) -> None:
        """Tira da duração uma espera que não faz parte do atendimento."""
        self._inicio += segundos

    def marcar_primeiro_trecho(self) -> None:
        if self.primeiro_trecho_ms is None:
            self.primeiro_trecho_ms = self.decorrido_ms()

    def anotar(self, etapa: Etapa) -> None:
        self.etapas.append(etapa)

    @property
    def custo_usd(self) -> float:
        return sum(e.custo_usd for e in self.etapas)


def gravar_rastro(pool: Pool, rastro: Rastro) -> None:
    duracao = rastro.decorrido_ms()
    try:
        with pool.connection() as conexao, conexao.transaction():
            conexao.execute(
                "INSERT INTO rastros (id, conversa_id, cliente_id, versao, iniciado_em, duracao_ms,"
                " primeiro_trecho_ms, custo_usd, situacao)"
                " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
                [
                    rastro.id,
                    rastro.conversa,
                    rastro.cliente_id,
                    rastro.versao,
                    rastro.iniciado_em,
                    duracao,
                    rastro.primeiro_trecho_ms,
                    rastro.custo_usd,
                    rastro.situacao,
                ],
            )
            with conexao.cursor() as cursor:
                cursor.executemany(
                    "INSERT INTO etapas (rastro_id, ordem, tipo, nome, duracao_ms, tokens_entrada,"
                    " tokens_saida, custo_usd, detalhes)"
                    " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
                    [
                        (
                            rastro.id,
                            ordem,
                            e.tipo,
                            e.nome,
                            e.duracao_ms,
                            e.tokens_entrada,
                            e.tokens_saida,
                            e.custo_usd,
                            Jsonb(_sem_dados_pessoais(e.detalhes)),
                        )
                        for ordem, e in enumerate(rastro.etapas, start=1)
                    ],
                )
    except Exception:
        log.warning("Não foi possível gravar o rastro %s", rastro.id, exc_info=True)


def _sem_dados_pessoais(detalhes: dict[str, Any]) -> Any:
    return json.loads(ocultar_dados_pessoais(json.dumps(detalhes, ensure_ascii=False)))


def ler_rastros(pool: Pool, conversa: UUID) -> dict[str, Any]:
    with pool.connection() as conexao:
        rastros = conexao.execute(
            "SELECT id, versao, iniciado_em, duracao_ms, primeiro_trecho_ms, custo_usd, situacao"
            " FROM rastros WHERE conversa_id = %s ORDER BY iniciado_em",
            [conversa],
        ).fetchall()
        etapas = conexao.execute(
            "SELECT rastro_id, tipo, nome, duracao_ms, tokens_entrada, tokens_saida, custo_usd,"
            " detalhes FROM etapas WHERE rastro_id = ANY(%s) ORDER BY rastro_id, ordem",
            [[r["id"] for r in rastros]],
        ).fetchall()
    for rastro in rastros:
        rastro["etapas"] = [
            {chave: valor for chave, valor in e.items() if chave != "rastro_id"}
            for e in etapas
            if e["rastro_id"] == rastro["id"]
        ]
    return {
        "conversa": conversa,
        "custo_total_usd": sum(r["custo_usd"] for r in rastros),
        "ferramentas": [
            e["nome"] for r in rastros for e in r["etapas"] if e["tipo"] == "ferramenta"
        ],
        "mensagens": rastros,
    }
