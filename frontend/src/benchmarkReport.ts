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
  correct_routes?: number;
  recall_at_k?: number;
  reciprocal_rank_at_k?: number;
  questions: number;
  passed: number;
  citation_precision: number | null;
  citation_recall: number | null;
  faithfulness: number | null;
  abstention_accuracy: number | null;
  median_latency_ms: number;
};

type AnswerCase = {
  group?: string;
  route_correct?: boolean;
  expected_tool?: string | null;
  actual_tool?: string | null;
  tool_input?: string | null;
  intent?: Intent | null;
  blocked_location?: "local" | "external" | null;
  question?: string;
  ranking?: { relevant_ranks: number[] } | null;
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
  answer_passage_limit?: number;
  ollama: { model: string; version: string };
  summary: AnswerSummary;
  cases: AnswerCase[];
};

type Score = { correct: number; total: number; accuracy: number };
type Intent = "documentation" | "operation" | "unrelated";
type ToolCase = {
  expected_intent?: Intent;
  masked_example?: boolean;
  blocked_location?: "local" | "external";
  predicted_intent?: Intent | null;
  id: string;
  question: string;
  expected_tool: string | null;
  actual_tool: string | null;
  required_terms?: string[];
  source_id?: string;
  arguments: { query?: string; source_id?: string } | null;
  latency_ms: number;
  passed: boolean;
  completion: { eval_count?: number | null; done_reason?: string | null };
};

export type ToolReport = {
  planner?: "native" | "structured";
  prompt_variant?: "original" | "examples" | "intent" | "references" | "capabilities" | "guarded" | "categories" | "scoped" | "contextual";
  dataset: string;
  dataset_sha256: string;
  ollama: { model: string; version: string };
  summary: {
    tool_selection: Score;
    arguments: Score;
    abstention: Score;
    pairs?: Score;
    intent?: Score;
    overall: Score;
    median_latency_ms: number;
    max_latency_ms: number;
  };
  cases: ToolCase[];
};

export type EvaluationReport =
  | { kind: "tools"; data: ToolReport }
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
    (value.recall_at_k === undefined || isRate(value.recall_at_k)) &&
    (value.reciprocal_rank_at_k === undefined || isRate(value.reciprocal_rank_at_k)) &&
    isPositiveInteger(value.questions) &&
    (value.correct_routes === undefined || (isCount(value.correct_routes) && value.correct_routes <= value.questions)) &&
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
    (value.group === undefined || typeof value.group === "string") &&
    (value.route_correct === undefined || typeof value.route_correct === "boolean") &&
    (value.intent == null || isIntent(value.intent)) &&
    (value.blocked_location == null || value.blocked_location === "local" || value.blocked_location === "external") &&
    [value.expected_tool, value.actual_tool, value.tool_input].every(item => item == null || typeof item === "string") &&
    (value.question === undefined || typeof value.question === "string") &&
    (value.ranking == null || (isRecord(value.ranking) &&
      Array.isArray(value.ranking.relevant_ranks) && value.ranking.relevant_ranks.every(isPositiveInteger))) &&
    (value.run === undefined || isPositiveInteger(value.run)) &&
    typeof value.passed === "boolean" &&
    (value.expected_status === "answered" || value.expected_status === "abstained") &&
    isCount(value.expected_citations) &&
    isCount(value.matched_citations) &&
    isNonnegativeNumber(value.latency_ms) &&
    isAnswer(value.response)
  );
}

function isScore(value: unknown): value is Score {
  return isRecord(value) && isCount(value.correct) && isPositiveInteger(value.total) &&
    value.correct <= value.total && isRate(value.accuracy);
}

function isIntent(value: unknown): value is Intent {
  return value === "documentation" || value === "operation" || value === "unrelated";
}

function isToolCase(row: unknown): row is ToolCase {
  if (!isRecord(row) || !isRecord(row.completion)) return false;
  const { eval_count, done_reason } = row.completion;
  const args = row.arguments;
  return typeof row.id === "string" && typeof row.question === "string" &&
    (row.expected_intent === undefined || isIntent(row.expected_intent)) &&
    (row.masked_example === undefined || typeof row.masked_example === "boolean") &&
    (row.blocked_location === undefined || row.blocked_location === "local" || row.blocked_location === "external") &&
    (row.predicted_intent == null || isIntent(row.predicted_intent)) &&
    (row.expected_tool === null || typeof row.expected_tool === "string") &&
    (row.actual_tool === null || typeof row.actual_tool === "string") &&
    (row.source_id === undefined || typeof row.source_id === "string") &&
    (row.required_terms === undefined || (Array.isArray(row.required_terms) &&
      row.required_terms.every((term) => typeof term === "string"))) &&
    (args === null || (isRecord(args) &&
      (args.query === undefined || typeof args.query === "string") &&
      (args.source_id === undefined || typeof args.source_id === "string"))) &&
    (eval_count == null || isCount(eval_count)) &&
    (done_reason == null || typeof done_reason === "string") &&
    isNonnegativeNumber(row.latency_ms) && typeof row.passed === "boolean";
}

function isToolReport(value: unknown): value is ToolReport {
  if (!isRecord(value) || !isRecord(value.summary) || !isRecord(value.ollama)) return false;
  const summary = value.summary;
  return typeof value.dataset === "string" && typeof value.dataset_sha256 === "string" &&
    (value.planner === undefined || value.planner === "native" || value.planner === "structured") &&
    (value.prompt_variant === undefined || value.prompt_variant === "original" ||
      (value.planner === "structured" &&
        (value.prompt_variant === "examples" || value.prompt_variant === "intent" ||
          value.prompt_variant === "references" || value.prompt_variant === "capabilities" ||
          value.prompt_variant === "guarded" || value.prompt_variant === "categories" ||
          value.prompt_variant === "scoped" || value.prompt_variant === "contextual"))) &&
    typeof value.ollama.model === "string" && typeof value.ollama.version === "string" &&
    isScore(summary.tool_selection) && isScore(summary.arguments) &&
    isScore(summary.abstention) && isScore(summary.overall) &&
    (summary.intent === undefined || isScore(summary.intent)) &&
    (summary.pairs === undefined || isScore(summary.pairs)) &&
    isNonnegativeNumber(summary.median_latency_ms) && isNonnegativeNumber(summary.max_latency_ms) &&
    Array.isArray(value.cases) && value.cases.length === summary.overall.total &&
    value.cases.every(isToolCase);
}

export function parseReport(value: unknown): EvaluationReport {
  if (isToolReport(value)) return { kind: "tools", data: value };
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
      (value.answer_passage_limit === undefined || isPositiveInteger(value.answer_passage_limit)) &&
      isAnswerSummary(value.summary) &&
      Array.isArray(value.cases) &&
      value.cases.every(isAnswerCase)
    ) {
      return { kind: "answers", data: value as AnswerReport };
    }
  }
  throw new Error("Choose a JSON report from Atlas’s retrieval, answer or timed tool benchmark.");
}
