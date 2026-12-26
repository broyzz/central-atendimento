# central-atendimento

Atendimento com agentes de IA, memória e aprovação humana

Em desenvolvimento. O plano está em [docs/spec.md](docs/spec.md).

## Como rodar

```powershell
uv sync
Copy-Item .env.example .env
uv run fastapi dev src/central_atendimento/main.py --port 8006
```

## Qualidade

```powershell
uv run pytest
uv run ruff check .
uv run mypy
```
