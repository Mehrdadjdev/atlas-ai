from __future__ import annotations

from functools import cache
from threading import Lock
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from sentence_transformers import CrossEncoder

RERANKER_ID = "cross-encoder/ms-marco-MiniLM-L6-v2"
RERANKER_REVISION = "233902d25c440f23af6f7d6e94d2946bac0bee0a"

_model_load_lock = Lock()


class RerankerUnavailable(RuntimeError):
    """The optional runtime or its cached reranker could not be loaded."""


@cache
def _load_reranker(*, local_files_only: bool) -> CrossEncoder:
    try:
        from sentence_transformers import CrossEncoder
        from torch import nn

        return CrossEncoder(
            RERANKER_ID,
            revision=RERANKER_REVISION,
            device="cpu",
            local_files_only=local_files_only,
            trust_remote_code=False,
            max_length=512,
            activation_fn=nn.Identity(),
            model_kwargs={"use_safetensors": True},
        )
    except (ImportError, OSError) as error:
        raise RerankerUnavailable from error


def score_passages(query: str, passages: list[str]) -> list[float]:
    """Score each question-passage pair in input order."""
    if not passages:
        return []

    with _model_load_lock:
        model = _load_reranker(local_files_only=True)
    return model.predict(
        [(query, passage) for passage in passages], show_progress_bar=False
    ).tolist()


if __name__ == "__main__":
    _load_reranker(local_files_only=False)
    print(f"Cached {RERANKER_ID} at revision {RERANKER_REVISION}.")
