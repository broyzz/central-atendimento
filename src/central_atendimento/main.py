from fastapi import FastAPI

app = FastAPI(title="central-atendimento")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
