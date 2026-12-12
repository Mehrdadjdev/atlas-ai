type Source = { source_id: string; text: string };

export type SourcePassage = Source &
  ({ page_number: number } | { start_line: number; end_line: number });

export type Citation = {
  number: number;
  quote: string;
  chunk: SourcePassage;
};

export type Answer =
  | { status: "answered"; answer: string; citations: Citation[] }
  | { status: "abstained"; answer: null; citations: [] };

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

function isPositiveInteger(value: unknown): value is number {
  return typeof value === "number" && Number.isSafeInteger(value) && value > 0;
}

function isSourcePassage(value: unknown): value is SourcePassage {
  if (!isRecord(value) || typeof value.source_id !== "string" || typeof value.text !== "string") {
    return false;
  }
  if ("page_number" in value) {
    return isPositiveInteger(value.page_number);
  }
  return (
    isPositiveInteger(value.start_line) &&
    isPositiveInteger(value.end_line) &&
    value.start_line <= value.end_line
  );
}

function isCitation(value: unknown, index: number): value is Citation {
  return (
    isRecord(value) &&
    value.number === index + 1 &&
    typeof value.quote === "string" &&
    value.quote.trim().length > 0 &&
    isSourcePassage(value.chunk) &&
    value.chunk.text.includes(value.quote)
  );
}

function isAnswer(value: unknown): value is Answer {
  if (!isRecord(value) || !Array.isArray(value.citations)) {
    return false;
  }
  if (value.status === "abstained") {
    return value.answer === null && value.citations.length === 0;
  }
  return (
    value.status === "answered" &&
    typeof value.answer === "string" &&
    value.citations.length > 0 &&
    value.citations.every(isCitation)
  );
}

export async function askAtlas(question: string): Promise<Answer> {
  let response: Response;
  try {
    response = await fetch("/api/answer", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question }),
    });
  } catch {
    throw new Error("Atlas is unreachable. Check that the local API is running, then try again.");
  }

  const data: unknown = await response.json().catch(() => undefined);
  if (!response.ok) {
    if (isRecord(data) && typeof data.detail === "string") {
      throw new Error(data.detail);
    }
    throw new Error("Atlas couldn’t answer. Check that the local API is running, then try again.");
  }
  if (!isAnswer(data)) {
    throw new Error("Atlas returned an unexpected response. Try asking again.");
  }
  return data;
}

export function sourceLocation(source: SourcePassage): string {
  if ("page_number" in source) {
    return `Page ${source.page_number}`;
  }
  if (source.start_line === source.end_line) {
    return `Line ${source.start_line}`;
  }
  return `Lines ${source.start_line}–${source.end_line}`;
}
