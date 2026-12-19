"""Store realistic documents in a disposable database and report what was accepted."""

import json
from io import BytesIO
from pathlib import Path
from time import perf_counter

from fastapi.testclient import TestClient
from pypdf import PdfWriter

from app.db import get_database_engine
from app.embeddings import _load_model
from app.main import app
from evaluation.benchmark import ROOT, _temporary_database

SENTENCE = (
    "The relay keeps a copy of every accepted message until the consumer confirms it. "
)


def blank_pdf() -> bytes:
    writer = PdfWriter()
    writer.add_blank_page(width=595, height=842)
    buffer = BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


def probes() -> list[tuple[str, str, bytes]]:
    """Return (label, filename, content). Repository files show real project documents."""
    table = "| Code | Meaning |\n| --- | --- |\n" + "".join(
        f"| E{n:03} | The relay rejected request type {n} and logged the sender. |\n"
        for n in range(40)
    )
    code = (
        "```sh\n"
        + "".join(f"relayctl queue inspect --shard {n} --verbose\n" for n in range(60))
        + "```\n"
    )
    generated = [
        (
            "32 short paragraphs",
            "short-32.txt",
            "\n\n".join(SENTENCE for _ in range(32)),
        ),
        (
            "33 short paragraphs",
            "short-33.txt",
            "\n\n".join(SENTENCE for _ in range(33)),
        ),
        (
            "513 short paragraphs",
            "short-513.txt",
            "\n\n".join(SENTENCE for _ in range(513)),
        ),
        ("One 300-word paragraph on one line", "long-line.txt", SENTENCE * 22),
        (
            "One paragraph wrapped over 45 lines",
            "wrapped.txt",
            (SENTENCE.strip() + "\n") * 45,
        ),
        ("Markdown table with 40 rows", "table.md", table),
        ("Fenced code block with 60 lines", "code.md", code),
    ]
    files = [
        "README.md",
        "docs/ACCESS.md",
        "docs/DEPLOYMENT.md",
        "docs/PROGRESS.md",
        "evaluation/README.md",
        "tests/fixtures/pdf-pagination.pdf",
    ]
    return (
        [(path, Path(path).name, (ROOT / path).read_bytes()) for path in files]
        + [(label, name, text.encode()) for label, name, text in generated]
        + [("PDF page without text", "blank.pdf", blank_pdf())]
    )


def main() -> None:
    model = _load_model(local_files_only=True)
    limit = model.max_seq_length
    rows = []
    with _temporary_database() as engine:
        overrides = app.dependency_overrides
        app.dependency_overrides = overrides | {get_database_engine: lambda: engine}
        try:
            with TestClient(app) as client:
                for label, name, content in probes():
                    preview = client.post(
                        "/ingestion/preview", files={"file": (name, content)}
                    )
                    chunks = preview.json().get("chunks", [])
                    # The model's own tokenizer checks the passages independently.
                    lengths = model.tokenizer(
                        [chunk["text"] for chunk in chunks] or [""],
                        truncation=False,
                        return_length=True,
                        verbose=False,
                    )["length"]
                    started = perf_counter()
                    stored = client.post(
                        "/ingestion/documents",
                        data={"source_id": label},
                        files={"file": (name, content)},
                    )
                    rows.append(
                        {
                            "document": label,
                            "bytes": len(content),
                            "passages": len(chunks),
                            "longest_passage_tokens": max(lengths) if chunks else 0,
                            "passages_over_token_limit": sum(n > limit for n in lengths)
                            if chunks
                            else 0,
                            "status": stored.status_code,
                            "seconds": round(perf_counter() - started, 2),
                            "detail": None
                            if stored.is_success
                            else stored.json().get("detail"),
                        }
                    )
        finally:
            app.dependency_overrides = overrides
    print(json.dumps({"token_limit": limit, "documents": rows}, indent=2))


if __name__ == "__main__":
    main()
