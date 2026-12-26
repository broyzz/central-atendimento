"""Busca das políticas da loja, com a pesquisa de texto do PostgreSQL em português."""

from dataclasses import dataclass
from typing import TYPE_CHECKING

from psycopg import Connection
from psycopg.rows import DictRow

from central_atendimento.texto import normalizar

if TYPE_CHECKING:
    from central_atendimento.banco import Pool

MAXIMO_DE_POLITICAS = 3


@dataclass(frozen=True)
class Politica:
    id: str
    titulo: str
    texto: str


def gravar_politica(
    conexao: Connection[DictRow], id: str, titulo: str, palavras: str, texto: str
) -> None:
    """Indexa com pesos: A para o título, B para as palavras-chave e D para o texto."""
    conexao.execute(
        "INSERT INTO politicas (id, titulo, palavras, texto, busca) VALUES (%s, %s, %s, %s,"
        " setweight(to_tsvector('portuguese', %s), 'A')"
        " || setweight(to_tsvector('portuguese', %s), 'B')"
        " || setweight(to_tsvector('portuguese', %s), 'D'))",
        [id, titulo, palavras, texto, *map(normalizar, (titulo, palavras, texto))],
    )


def buscar_politicas(pool: "Pool", consulta: str) -> list[Politica]:
    """As políticas mais relevantes, ou nenhuma.

    Basta uma palavra em comum, mas ela precisa estar no título ou nas palavras-chave (AB). Sem
    isso, qualquer pergunta com "loja" ou "produto" traria políticas que não a respondem.
    """
    with pool.connection() as conexao:
        linhas = conexao.execute(
            "WITH palavras AS ("
            "  SELECT unnest(tsvector_to_array(to_tsvector('portuguese', %s))) AS palavra"
            "), consulta AS ("
            "  SELECT string_agg(quote_literal(palavra), ' | ')::tsquery AS ampla,"
            "         string_agg(quote_literal(palavra) || ':AB', ' | ')::tsquery AS exigida"
            "  FROM palavras"
            ") SELECT id, titulo, texto FROM politicas, consulta"
            " WHERE busca @@ exigida ORDER BY ts_rank(busca, ampla) DESC, id LIMIT %s",
            [normalizar(consulta), MAXIMO_DE_POLITICAS],
        ).fetchall()
    return [Politica(**linha) for linha in linhas]
