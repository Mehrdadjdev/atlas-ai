from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.answer_api import router as answer_router
from app.embeddings import EmbeddingInputTooLong, EmbeddingModelUnavailable
from app.ingestion_api import router as ingestion_router
from app.reranker import RerankerUnavailable
from app.search_api import router as search_router
from app.tool_api import router as tool_router

app = FastAPI(
    title="Atlas AI",
    description="Enterprise Knowledge Assistant",
    version="0.1.0",
)
app.include_router(ingestion_router)
app.include_router(search_router)
app.include_router(answer_router)
app.include_router(tool_router)


@app.exception_handler(EmbeddingInputTooLong)
async def embedding_input_too_long(
    _request: Request, error: EmbeddingInputTooLong
) -> JSONResponse:
    return JSONResponse(status_code=422, content={"detail": str(error)})


@app.exception_handler(EmbeddingModelUnavailable)
async def embedding_model_unavailable(
    _request: Request, _error: EmbeddingModelUnavailable
) -> JSONResponse:
    return JSONResponse(
        status_code=503,
        content={
            "detail": "Set up the local model with `uv run --extra embeddings python -m app.embeddings`."
        },
    )


@app.exception_handler(RerankerUnavailable)
async def reranker_unavailable(
    _request: Request, _error: RerankerUnavailable
) -> JSONResponse:
    return JSONResponse(
        status_code=503,
        content={
            "detail": "Set up the local reranker with `uv run --extra embeddings python -m app.reranker`."
        },
    )


@app.get("/health")
async def health_check() -> dict[str, str]:
    return {
        "status": "ok",
        "service": "atlas-ai",
    }
