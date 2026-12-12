from fastapi import FastAPI

from app.ingestion_api import router as ingestion_router

app = FastAPI(
    title="Atlas AI",
    description="Enterprise Knowledge Assistant",
    version="0.1.0",
)
app.include_router(ingestion_router)


@app.get("/health")
async def health_check() -> dict[str, str]:
    return {
        "status": "ok",
        "service": "atlas-ai",
    }
