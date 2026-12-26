FROM python:3.13-slim

COPY --from=ghcr.io/astral-sh/uv:0.14 /uv /bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy PYTHONUNBUFFERED=1
WORKDIR /app

# As dependências mudam menos que o código, então ficam em uma camada própria.
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --locked --no-dev --no-install-project
COPY src ./src
RUN uv sync --locked --no-dev --no-editable

RUN useradd --no-create-home app
USER app

ENV PATH="/app/.venv/bin:$PATH" PORT=8006
EXPOSE 8006
HEALTHCHECK --interval=10s --timeout=3s --start-period=20s \
    CMD python -c "import os, urllib.request as r; r.urlopen(f'http://127.0.0.1:{os.environ[\"PORT\"]}/health')"
# As plataformas de nuvem definem a porta pela variável PORT.
CMD ["sh", "-c", "exec uvicorn central_atendimento.main:app --host 0.0.0.0 --port $PORT"]
