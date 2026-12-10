from fastapi import FastAPI

app = FastAPI(
    title="Atlas AI",
    description="Enterprise Knowledge Assistant",
    version="0.1.0",
)


@app.get("/health")
async def health_check() -> dict[str, str]:
    return {
        "status": "ok",
        "service": "atlas-ai",
    }
