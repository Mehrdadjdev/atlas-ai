import { isAnswer, isPositiveInteger } from "./answer";
import type { Answer } from "./answer";
import { isRecord, requestJson } from "./api";

const historyPath = "/api/answer/history";

export type HistorySummary = { id: number; question: string; created_at: string };
export type HistoryEntry = HistorySummary & { result: Answer };
export type HistoryPage = { entries: HistorySummary[]; next_before: number | null };

function isHistorySummary(value: unknown): value is HistorySummary {
  return (
    isRecord(value) &&
    isPositiveInteger(value.id) &&
    typeof value.question === "string" &&
    typeof value.created_at === "string" &&
    Number.isFinite(Date.parse(value.created_at))
  );
}

function readEntry(data: unknown): HistoryEntry {
  if (!isHistorySummary(data) || !("result" in data) || !isAnswer(data.result)) {
    throw new Error("Atlas returned an unexpected saved answer.");
  }
  return { ...data, result: data.result };
}

export async function submitQuestion(question: string): Promise<HistoryEntry> {
  const data = await requestJson(historyPath, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ question }),
  }, "Atlas couldn’t answer. Check that the local API is running, then try again.");
  return readEntry(data);
}

export async function openHistoryEntry(id: number): Promise<HistoryEntry> {
  const data = await requestJson(
    `${historyPath}/${id}`, {}, "Atlas couldn’t open this saved answer. Try again.",
  );
  const entry = readEntry(data);
  if (entry.id !== id) {
    throw new Error("Atlas returned a different saved answer.");
  }
  return entry;
}

export async function fetchHistory(before: number | null, signal: AbortSignal): Promise<HistoryPage> {
  const query = before === null ? "" : `?before=${before}`;
  const data = await requestJson(
    historyPath + query, { signal }, "Atlas couldn’t load conversation history. Try again.",
  );
  if (
    !isRecord(data) ||
    !Array.isArray(data.entries) ||
    !data.entries.every(isHistorySummary) ||
    (data.next_before !== null && !isPositiveInteger(data.next_before))
  ) {
    throw new Error("Atlas returned an unexpected history list.");
  }
  return { entries: data.entries, next_before: data.next_before };
}
