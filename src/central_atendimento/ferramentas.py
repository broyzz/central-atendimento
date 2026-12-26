"""Ferramentas que o agente pode usar.

O cliente vem do `Contexto`, preenchido pelo código a partir do token. Nenhuma ferramenta aceita o
cliente como argumento, então o modelo não tem como pedir dados de outra pessoa.
"""

from collections.abc import Callable
from dataclasses import asdict, dataclass
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from central_atendimento.acesso import Cliente
from central_atendimento.banco import Pool
from central_atendimento.memoria import Memoria
from central_atendimento.politicas import buscar_politicas
from central_atendimento.reembolsos import PEDIDO_NAO_ENCONTRADO, Motivo, Reembolsos

Resultado = dict[str, Any]


@dataclass(frozen=True)
class Contexto:
    pool: Pool
    cliente: Cliente
    reembolsos: Reembolsos
    memoria: Memoria


class Argumentos(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SemArgumentos(Argumentos):
    pass


class NumeroDoPedido(Argumentos):
    numero: int = Field(description="Número do pedido, por exemplo 1001")


class ConsultaDePolitica(Argumentos):
    consulta: str = Field(
        min_length=2, max_length=200, description="Assunto em poucas palavras, por exemplo 'troca'"
    )


class PedidoDeReembolso(NumeroDoPedido):
    motivo: Motivo = Field(
        description="'defeito' se o produto tem problema; 'arrependimento' se o cliente desistiu"
    )


class Preferencias(Argumentos):
    # Só letras: a preferência volta nas instruções do modelo e não pode carregar ordens.
    chamar_de: str | None = Field(
        default=None,
        max_length=30,
        pattern=r"^[^\W\d_]+( [^\W\d_]+)?$",
        description="Nome ou apelido pelo qual o cliente quer ser chamado",
    )
    respostas: Literal["curtas", "detalhadas"] | None = None


@dataclass(frozen=True)
class Ferramenta:
    nome: str
    descricao: str
    argumentos: type[Argumentos]
    executar: Callable[[Contexto, Any], Resultado]

    def esquema(self) -> dict[str, Any]:
        return self.argumentos.model_json_schema()


def _listar_pedidos(contexto: Contexto, _: SemArgumentos) -> Resultado:
    with contexto.pool.connection() as conexao:
        pedidos = conexao.execute(
            "SELECT id AS numero, situacao, comprado_em::text, total::text"
            " FROM pedidos WHERE cliente_id = %s ORDER BY comprado_em DESC, id DESC LIMIT 20",
            [contexto.cliente.id],
        ).fetchall()
    return {"pedidos": pedidos}


def _consultar_pedido(contexto: Contexto, argumentos: NumeroDoPedido) -> Resultado:
    with contexto.pool.connection() as conexao:
        pedido = conexao.execute(
            "SELECT id AS numero, situacao, comprado_em::text, entregue_em::text, rastreio,"
            " total::text FROM pedidos WHERE id = %s AND cliente_id = %s",
            [argumentos.numero, contexto.cliente.id],
        ).fetchone()
        if pedido is None:
            return {"erro": PEDIDO_NAO_ENCONTRADO}
        itens = conexao.execute(
            "SELECT produto, quantidade, preco::text FROM itens_pedido"
            " WHERE pedido_id = %s ORDER BY produto",
            [argumentos.numero],
        ).fetchall()
    return {**pedido, "itens": itens}


def _buscar_politica(contexto: Contexto, argumentos: ConsultaDePolitica) -> Resultado:
    encontradas = buscar_politicas(contexto.pool, argumentos.consulta)
    return {"politicas": [asdict(p) for p in encontradas]}


def _preparar_reembolso(contexto: Contexto, argumentos: PedidoDeReembolso) -> Resultado:
    return contexto.reembolsos.preparar(contexto.cliente.id, argumentos.numero, argumentos.motivo)


def _consultar_reembolsos(contexto: Contexto, _: SemArgumentos) -> Resultado:
    return {"reembolsos": contexto.reembolsos.do_cliente(contexto.cliente.id)}


def _salvar_preferencias(contexto: Contexto, argumentos: Preferencias) -> Resultado:
    novas = argumentos.model_dump(exclude_none=True)
    contexto.memoria.salvar_preferencias(contexto.cliente.id, novas)
    return {"salvas": novas}


LISTAR_PEDIDOS = Ferramenta(
    "listar_pedidos",
    "Lista os pedidos do cliente atual, do mais recente ao mais antigo.",
    SemArgumentos,
    _listar_pedidos,
)
CONSULTAR_PEDIDO = Ferramenta(
    "consultar_pedido",
    "Mostra situação, datas, rastreio, itens e total de um pedido do cliente atual.",
    NumeroDoPedido,
    _consultar_pedido,
)
BUSCAR_POLITICA = Ferramenta(
    "buscar_politica",
    "Busca as políticas da loja: troca, devolução, defeito, garantia, entrega, frete, pagamento,"
    " cancelamento, reembolso, nota fiscal, retirada e privacidade.",
    ConsultaDePolitica,
    _buscar_politica,
)
PREPARAR_REEMBOLSO = Ferramenta(
    "preparar_reembolso",
    "Abre um pedido de reembolso do valor total de um pedido do cliente atual. Não devolve"
    " dinheiro: o pedido fica pendente até uma pessoa aprovar. Use só quando o cliente"
    " pedir o reembolso.",
    PedidoDeReembolso,
    _preparar_reembolso,
)
CONSULTAR_REEMBOLSOS = Ferramenta(
    "consultar_reembolsos",
    "Lista os pedidos de reembolso do cliente atual e a situação de cada um.",
    SemArgumentos,
    _consultar_reembolsos,
)
SALVAR_PREFERENCIAS = Ferramenta(
    "salvar_preferencias",
    "Guarda como o cliente quer ser chamado e o tamanho das respostas. Use só quando ele pedir.",
    Preferencias,
    _salvar_preferencias,
)

FERRAMENTAS = (
    LISTAR_PEDIDOS,
    CONSULTAR_PEDIDO,
    BUSCAR_POLITICA,
    PREPARAR_REEMBOLSO,
    CONSULTAR_REEMBOLSOS,
    SALVAR_PREFERENCIAS,
)


def executar_ferramenta(
    ferramentas: tuple[Ferramenta, ...], contexto: Contexto, nome: str, argumentos: dict[str, Any]
) -> Resultado:
    """Valida e executa. Um pedido inválido do modelo vira um erro que ele consegue ler."""
    ferramenta = next((f for f in ferramentas if f.nome == nome), None)
    if ferramenta is None:
        return {"erro": f"A ferramenta {nome!r} não existe.", "chamada_invalida": True}
    try:
        validados = ferramenta.argumentos.model_validate(argumentos)
    except ValidationError as erro:
        problemas = "; ".join(
            f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in erro.errors(include_input=False)
        )
        return {"erro": f"Argumentos inválidos. {problemas}", "chamada_invalida": True}
    return ferramenta.executar(contexto, validados)
