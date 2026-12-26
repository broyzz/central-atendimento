"""Roda o projeto sem Docker, com um PostgreSQL embutido e um Redis simulado.

Uso: uv run python exemplos/sem_docker.py            inicia a API na porta 8006
     uv run python exemplos/sem_docker.py medir ...  roda a avaliação, com as opções dela

Serve para experimentar na própria máquina. Os dados ficam em .dados-locais/.
"""

import os
import sys
import threading
from pathlib import Path

import pixeltable_pgserver
from dotenv import dotenv_values
from fakeredis import TcpFakeServer

PASTA = Path(__file__).parent.parent / ".dados-locais"


def main() -> None:
    PASTA.mkdir(exist_ok=True)
    postgres = pixeltable_pgserver.get_server(PASTA / "postgres", cleanup_mode="stop")
    servidor_redis = TcpFakeServer(("127.0.0.1", 0))
    threading.Thread(target=servidor_redis.serve_forever, daemon=True).start()
    os.environ["DATABASE_URL"] = postgres.get_uri()
    os.environ["REDIS_URL"] = f"redis://127.0.0.1:{servidor_redis.server_address[1]}/0"

    # Antes de importar o projeto, que lê a configuração ao ser importado.
    if not (os.environ.get("GEMINI_API_KEY") or dotenv_values(".env").get("GEMINI_API_KEY")):
        os.environ["PROVEDOR"] = "simulado"
        if "gemini" not in sys.argv:  # com `medir --provedor gemini`, a avaliação avisa e para
            print("Sem GEMINI_API_KEY no .env: usando o modelo simulado.")

    if sys.argv[1:2] == ["medir"]:
        from central_atendimento import medicao

        del sys.argv[1]
        medicao.main()
    else:
        import uvicorn

        uvicorn.run("central_atendimento.main:app", port=8006)


if __name__ == "__main__":
    main()
