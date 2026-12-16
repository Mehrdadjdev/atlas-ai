import { isAnswer, isPositiveInteger } from "./answer";
import type { Answer } from "./answer";
import { isRecord } from "./api";

type Model = { id: string; revision: string };
type ReportMetadata = {
  dataset_version: number;
  dataset_sha256: string;
  repeats?: number;
  postgres: string;
  pgvector: string;
  embedding_model: Model;
  reranker_model: Model;
};

type RetrievalCase = {
  id: string;
  relevant_ranks: number[];
  recall_at_k: number;
  precision_at_k: number;
};

type RetrievalMethod = {
  recall_at_k: number;
  precision_at_k: number;
  mrr_at_k: number;
  median_latency_ms: number;
  cases: RetrievalCase[];
};

export type RetrievalReport = ReportMetadata & {
  k: number;
  answerable_questions: number;
  results: Record<string, RetrievalMethod>;
};

type AnswerSummary = {
  questions: number;
  passed: number;
  citation_precision: number | null;
  citation_recall: number | null;
  faithfulness: number | null;
  abstention_accuracy: number | null;
  median_latency_ms: number;
};

type AnswerCase = {
  id: string;
  run?: number;
  passed: boolean;
  expected_status: "answered" | "abstained";
  expected_citations: number;
  matched_citations: number;
  latency_ms: number;
  response: Answer;
};

export type AnswerReport = ReportMetadata & {
  ollama: { model: string; version: string };
  summary: AnswerSummary;
  cases: AnswerCase[];
};

export type EvaluationReport =
  | { kind: "retrieval"; data: RetrievalReport }
  | { kind: "answers"; data: AnswerReport };

function isNonnegativeNumber(value: unknown): value is number {
  return typeof value === "number" && Number.isFinite(value) && value >= 0;
}

function isCount(value: unknown): value is number {
  return isNonnegativeNumber(value) && Number.isSafeInteger(value);
}

function isRate(value: unknown): value is number {
  return isNonnegativeNumber(value) && value <= 1;
}

function isModel(value: unknown): value is Model {
  return isRecord(value) && typeof value.id === "string" && typeof value.revision === "string";
}

function hasMetadata(value: Record<string, unknown>): value is ReportMetadata & Record<string, unknown> {
  return (
    isPositiveInteger(value.dataset_version) &&
    typeof value.dataset_sha256 === "string" &&
    (value.repeats === undefined || isPositiveInteger(value.repeats)) &&
    typeof value.postgres === "string" &&
    typeof value.pgvector === "string" &&
    isModel(value.embedding_model) &&
    isModel(value.reranker_model)
  );
}

function isRetrievalCase(value: unknown): value is RetrievalCase {
  return (
    isRecord(value) &&
    typeof value.id === "string" &&
    Array.isArray(value.relevant_ranks) &&
    value.relevant_ranks.every(isPositiveInteger) &&
    isRate(value.recall_at_k) &&
    isRate(value.precision_at_k)
  );
}

function isRetrievalMethod(value: unknown): value is RetrievalMethod {
  return (
    isRecord(value) &&
    isRate(value.recall_at_k) &&
    isRate(value.precision_at_k) &&
    isRate(value.mrr_at_k) &&
    isNonnegativeNumber(value.median_latency_ms) &&
    Array.isArray(value.cases) &&
    value.cases.every(isRetrievalCase)
  );
}

function isAnswerSummary(value: unknown): value is AnswerSummary {
  return (
    isRecord(value) &&
    isPositiveInteger(value.questions) &&
    isCount(value.passed) &&
    value.passed <= value.questions &&
    [value.citation_precision, value.citation_recall, value.faithfulness, value.abstention_accuracy]
      .every((metric) => metric === null || isRate(metric)) &&
    isNonnegativeNumber(value.median_latency_ms)
  );
}

function isAnswerCase(value: unknown): value is AnswerCase {
  return (
    isRecord(value) &&
    typeof value.id === "string" &&
    (value.run === undefined || isPositiveInteger(value.run)) &&
    typeof value.passed === "boolean" &&
    (value.expected_status === "answered" || value.expected_status === "abstained") &&
    isCount(value.expected_citations) &&
    isCount(value.matched_citations) &&
    isNonnegativeNumber(value.latency_ms) &&
    isAnswer(value.response)
  );
}

export function parseReport(value: unknown): EvaluationReport {
  if (isRecord(value) && hasMetadata(value)) {
    if (
      isPositiveInteger(value.k) &&
      isPositiveInteger(value.answerable_questions) &&
      isRecord(value.results) &&
      Object.values(value.results).length > 0 &&
      Object.values(value.results).every(isRetrievalMethod)
    ) {
      return { kind: "retrieval", data: value as RetrievalReport };
    }

    if (
      isRecord(value.ollama) &&
      typeof value.ollama.model === "string" &&
      typeof value.ollama.version === "string" &&
      isAnswerSummary(value.summary) &&
      Array.isArray(value.cases) &&
      value.cases.every(isAnswerCase)
    ) {
      return { kind: "answers", data: value as AnswerReport };
    }
  }
  throw new Error("Choose a JSON report from Atlas’s retrieval or answer benchmark.");
}
