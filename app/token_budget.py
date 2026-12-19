"""Count and fit passage tokens the way the embedding model does, without loading it.

The embedding model truncates input after TOKEN_LIMIT tokens, so a longer passage would
be indexed by its opening only. The tokenizer file is the one published with the pinned
model revision. Counting needs only the small tokenizers library, so chunking gives the
same passages whether or not the model is installed.
"""

from functools import cache
from math import ceil
from pathlib import Path

from tokenizers import Tokenizer

TOKEN_LIMIT = 256
SECTION_TOKEN_LIMIT = 64
SPECIAL_TOKENS = 2
TOKENIZER_FILE = Path(__file__).with_name("data") / "all-MiniLM-L6-v2-tokenizer.json"

_SENTENCE_ENDS = (".", "!", "?", '."', '!"', '?"', ".)", "!)", "?)")


@cache
def _tokenizer() -> Tokenizer:
    tokenizer = Tokenizer.from_file(str(TOKENIZER_FILE))
    tokenizer.no_truncation()
    tokenizer.no_padding()
    return tokenizer


def count_tokens(text: str) -> int:
    """Return the model's input length for the text, including its two markers."""
    return len(_tokenizer().encode(text).ids)


def balanced_target(total: int, budget: int) -> int:
    """Return an even share of the total for the fewest parts that fit the budget."""
    return ceil(total / ceil(total / budget))


def split_to_fit(text: str, *, limit: int = TOKEN_LIMIT) -> list[str]:
    """Cut text into exact slices that each fit the limit.

    Cuts fall between words. A sentence end near an even share is preferred, then the
    last space before it. Slices are stripped of surrounding whitespace.
    """
    encoding = _tokenizer().encode(text, add_special_tokens=False)
    starts = [start for start, _ in encoding.offsets]
    words = encoding.word_ids
    budget = limit - SPECIAL_TOKENS
    if len(starts) <= budget:
        return [text.strip()] if text.strip() else []

    target = balanced_target(len(starts), budget)
    pieces: list[str] = []
    first = 0
    while len(starts) - first > budget:
        cut = _choose_cut(text, starts, words, first, target, budget)
        pieces.append(text[starts[first] : starts[cut]].strip())
        first = cut
    pieces.append(text[starts[first] :].strip())
    return [piece for piece in pieces if piece]


def _choose_cut(
    text: str,
    starts: list[int],
    words: list[int | None],
    first: int,
    target: int,
    budget: int,
) -> int:
    """Pick the token that starts the next slice, between first + 1 and first + budget."""
    candidates = [
        index
        for index in range(first + 1, first + budget + 1)
        if words[index] != words[index - 1]
    ]
    if not candidates:
        return first + budget

    ideal = first + target
    sentence_ends = [
        index
        for index in candidates
        if index - first >= target // 2
        and text[starts[index] - 1].isspace()
        and text[: starts[index]].rstrip().endswith(_SENTENCE_ENDS)
    ]
    if sentence_ends:
        return min(sentence_ends, key=lambda index: abs(index - ideal))

    before_ideal = [index for index in candidates if index <= ideal] or candidates[:1]
    spaced = [index for index in before_ideal if text[starts[index] - 1].isspace()]
    return (spaced or before_ideal)[-1]
