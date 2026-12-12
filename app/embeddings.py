from __future__ import annotations

from functools import cache
from threading import Lock
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from sentence_transformers import SentenceTransformer

MODEL_ID = "sentence-transformers/all-MiniLM-L6-v2"
MODEL_REVISION = "1110a243fdf4706b3f48f1d95db1a4f5529b4d41"
MODEL_DIMENSIONS = 384

_model_load_lock = Lock()


class EmbeddingModelUnavailable(RuntimeError):
    """The optional runtime or its cached model could not be loaded."""


class EmbeddingInputTooLong(ValueError):
    """A passage would be truncated by the model."""


@cache
def _load_model(*, local_files_only: bool) -> SentenceTransformer:
    try:
        from sentence_transformers import SentenceTransformer

        return SentenceTransformer(
            MODEL_ID,
            revision=MODEL_REVISION,
            device="cpu",
            local_files_only=local_files_only,
            trust_remote_code=False,
            model_kwargs={"use_safetensors": True},
        )
    except (ImportError, OSError) as error:
        raise EmbeddingModelUnavailable from error


def embed_passages(texts: list[str]) -> list[list[float]]:
    """Encode each passage with the cached local model in input order."""
    if not texts:
        return []

    with _model_load_lock:
        model = _load_model(local_files_only=True)

    tokens = model.tokenizer(texts, truncation=False, return_length=True, verbose=False)
    limit = model.max_seq_length
    for position, length in enumerate(tokens["length"], start=1):
        if length > limit:
            raise EmbeddingInputTooLong(f"Passage {position} exceeds {limit} tokens.")

    return model.encode(
        texts, normalize_embeddings=True, show_progress_bar=False
    ).tolist()


if __name__ == "__main__":
    _load_model(local_files_only=False)
    print(f"Cached {MODEL_ID} at revision {MODEL_REVISION}.")
