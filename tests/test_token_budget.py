import random
from hashlib import sha256
from pathlib import Path

import pytest

from app.embeddings import EmbeddingModelUnavailable, _load_model
from app.token_budget import (
    TOKEN_LIMIT,
    TOKENIZER_FILE,
    balanced_target,
    count_tokens,
    split_to_fit,
)

SENTENCE = (
    "The relay keeps a copy of every accepted message until the consumer confirms it. "
)
SAMPLES = [
    "",
    "hello world",
    "Error GW-3001 appears after v4.2.1 — naïve café.\n| a | b |\n",
    "日本語 text ünïcödé 0xDEADBEEF",
    "x" * 900,
    SENTENCE * 22,
]


def squeeze(text: str) -> str:
    return "".join(text.split())


def test_tokenizer_file_is_the_one_published_with_the_embedding_model():
    # tokenizer.json of sentence-transformers/all-MiniLM-L6-v2 at MODEL_REVISION.
    assert sha256(TOKENIZER_FILE.read_bytes()).hexdigest() == (
        "be50c3628f2bf5bb5e3a7f17b1f74611b2561a3a27eeab05e5aa30f411572037"
    )


def test_count_includes_the_two_markers_and_ignores_the_published_truncation():
    assert count_tokens("") == 2
    assert count_tokens("hello world") == 4
    assert count_tokens(SENTENCE * 22) == 332


def test_count_matches_the_embedding_model_when_it_is_installed():
    try:
        model = _load_model(local_files_only=True)
    except EmbeddingModelUnavailable:
        pytest.skip("The embedding model is not cached.")
    documents = [
        path.read_text(encoding="utf-8")
        for path in sorted(Path("evaluation/corpus").glob("*.*"))
    ]
    texts = SAMPLES + documents

    lengths = model.tokenizer(
        texts, truncation=False, return_length=True, verbose=False
    )["length"]

    assert model.max_seq_length == TOKEN_LIMIT
    assert [count_tokens(text) for text in texts] == list(lengths)


def test_short_text_stays_whole():
    assert split_to_fit("  One short sentence.  ") == ["One short sentence."]
    assert split_to_fit(" \n ") == []


def test_long_text_is_cut_at_sentence_ends_into_even_slices():
    text = SENTENCE * 22

    pieces = split_to_fit(text)

    assert len(pieces) == 2
    assert pieces == [(SENTENCE * 11).strip(), (SENTENCE * 11).strip()]


def test_text_without_sentences_is_cut_between_words():
    text = " ".join(f"token{number}" for number in range(400))

    pieces = split_to_fit(text)

    assert len(pieces) > 1
    assert " ".join(pieces) == text
    assert all(count_tokens(piece) <= TOKEN_LIMIT for piece in pieces)


def test_text_without_spaces_is_still_cut_to_fit():
    text = "/".join(f"segment{number}" for number in range(300))

    pieces = split_to_fit(text)

    assert "".join(pieces) == text
    assert all(count_tokens(piece) <= TOKEN_LIMIT for piece in pieces)


@pytest.mark.parametrize("seed", range(20))
def test_slices_always_fit_and_lose_no_text(seed):
    rng = random.Random(seed)
    alphabet = [
        "relay",
        "GW-3001",
        "v4.2.1",
        "é",
        "日本",
        "x" * 120,
        "a.b/c",
        "end.",
        "\t",
    ]
    text = " ".join(rng.choice(alphabet) for _ in range(rng.randint(1, 900)))
    limit = rng.choice([16, 64, TOKEN_LIMIT])

    pieces = split_to_fit(text, limit=limit)

    assert all(count_tokens(piece) <= limit for piece in pieces)
    assert squeeze("".join(pieces)) == squeeze(text)
    position = 0
    for piece in pieces:
        position = text.index(piece, position) + len(piece)


def test_balanced_target_shares_the_total_between_the_fewest_parts():
    assert balanced_target(254, 254) == 254
    assert balanced_target(255, 254) == 128
    assert balanced_target(847, 254) == 212
