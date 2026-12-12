from types import SimpleNamespace

import pytest

from app import embeddings


def test_embed_passages_rejects_input_before_model_truncation(monkeypatch):
    def tokenize(texts, *, truncation, return_length, verbose):
        assert texts == ["short passage", "long passage"]
        assert not truncation
        assert return_length
        return {"length": [6, 257]}

    def load_model(*, local_files_only):
        assert local_files_only
        return SimpleNamespace(tokenizer=tokenize, max_seq_length=256)

    monkeypatch.setattr(embeddings, "_load_model", load_model)

    with pytest.raises(embeddings.EmbeddingInputTooLong, match="Passage 2 exceeds 256"):
        embeddings.embed_passages(["short passage", "long passage"])
