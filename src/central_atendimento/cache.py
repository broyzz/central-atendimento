"""Cache de respostas sobre políticas, no Redis.

Só guarda o que serve para qualquer pessoa. A pergunta precisa ser formada apenas por palavras das
políticas e palavras comuns do português: um nome, um número ou um endereço
já impede o uso do cache.
"""

import hashlib
import json
import logging
import re
from dataclasses import asdict, dataclass
from importlib.resources import files

import redis
from redis.backoff import NoBackoff
from redis.retry import Retry

from central_atendimento.banco import Pool
from central_atendimento.texto import normalizar

log = logging.getLogger(__name__)

VALIDADE_EM_SEGUNDOS = 24 * 60 * 60

_COMUNS = files("central_atendimento").joinpath("dados", "palavras_comuns.txt")
PALAVRAS_COMUNS = frozenset(_COMUNS.read_text(encoding="utf-8").split())


def conectar_redis(url: str) -> redis.Redis:
    """Desiste em meio segundo: com o Redis fora do ar, é melhor seguir sem cache."""
    return redis.Redis.from_url(
        url,
        decode_responses=True,
        socket_timeout=0.5,
        socket_connect_timeout=0.5,
        retry=Retry(NoBackoff(), 0),
    )


@dataclass(frozen=True)
class RespostaGuardada:
    texto: str
    fontes: list[str]
    fatos: list[str]


class CacheDeRespostas:
    def __init__(self, cliente: redis.Redis, pool: Pool, versao: str) -> None:
        """A `versao` muda com modelos e instruções. Uma política alterada também muda a chave."""
        self._redis = cliente
        with pool.connection() as conexao:
            politicas = conexao.execute(
                "SELECT id, titulo, texto, busca::text FROM politicas ORDER BY id"
            ).fetchall()
            palavras = conexao.execute("SELECT palavras FROM politicas").fetchall()
        textos = [p["titulo"] + " " + p["texto"] for p in politicas]
        textos += [p["palavras"] for p in palavras]
        self._vocabulario = PALAVRAS_COMUNS.union(*(_palavras(t) for t in textos))
        self._prefixo = hashlib.sha256(f"{versao}{politicas}".encode()).hexdigest()[:16]

    def chave(self, pergunta: str) -> str | None:
        """None quando a pergunta pode ter algo pessoal."""
        palavras = _palavras(pergunta)
        if not palavras or not self._vocabulario.issuperset(palavras):
            return None
        resumo = hashlib.sha256(" ".join(palavras).encode()).hexdigest()
        return f"resposta:{self._prefixo}:{resumo}"

    def ler(self, chave: str) -> RespostaGuardada | None:
        try:
            guardada = self._redis.get(chave)
            return RespostaGuardada(**json.loads(str(guardada))) if guardada else None
        except (redis.RedisError, ValueError, TypeError):
            log.warning("Cache indisponível na leitura", exc_info=True)
            return None

    def guardar(self, chave: str, resposta: RespostaGuardada) -> None:
        try:
            texto = json.dumps(asdict(resposta), ensure_ascii=False)
            self._redis.set(chave, texto, ex=VALIDADE_EM_SEGUNDOS)
        except redis.RedisError:
            log.warning("Cache indisponível na gravação", exc_info=True)


def _palavras(texto: str) -> list[str]:
    """Mantém números e e-mails como palavras, para eles impedirem o uso do cache."""
    return re.findall(r"[\w@.+-]*\w", normalizar(texto))
