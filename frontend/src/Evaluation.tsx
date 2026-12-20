import { useEffect, useRef, useState } from "react";
import { sourceLocation } from "./answer";
import { parseReport } from "./benchmarkReport";
import type { AnswerReport, EvaluationReport, RetrievalReport, ToolReport } from "./benchmarkReport";

const bundledReports = [
  { id: "retrieval-v1", label: "Retrieval · Dataset v1" },
  { id: "retrieval-v2", label: "Retrieval · Dataset v2" },
  { id: "answers-v1", label: "Answers · Dataset v1" },
  { id: "answers-v2", label: "Answers · Dataset v2" },
  { id: "answers-v4-original", label: "Answers · Original examples v4" },
  { id: "answers-v4-masked", label: "Answers · Masked examples v4" },
  { id: "answers-v4-typed", label: "Answers · Type preserved v4" },
  { id: "answers-v5-masked", label: "Workflow · Generic mask v5" },
  { id: "answers-v5-typed", label: "Workflow · Type preserved v5" },
  { id: "answers-v6-masked", label: "Workflow · Generic mask v6" },
  { id: "answers-v6-typed", label: "Workflow · Type preserved v6" },
  { id: "answers-v6-ranked", label: "Workflow · Ranked document reads v6" },
  { id: "answers-v5-extended", label: "Workflow · Support v5" },
  { id: "answers-v6-extended", label: "Workflow · Support v6" },
  { id: "retrieval-v7", label: "Retrieval · Stress v7" },
  { id: "answers-v7", label: "Answers · Stress v7" },
  { id: "answers-v7-extended", label: "Workflow · Support on stress v7" },
  { id: "retrieval-v7-phase7", label: "Retrieval · Stress v7 after Phase 7" },
  { id: "answers-v7-phase7", label: "Answers · Stress v7 after Phase 7" },
  { id: "answers-v7-phase7-extended", label: "Workflow · Stress v7 after Phase 7" },
  { id: "answers-v8-baseline-extended", label: "Workflow · Holdout v8 before Phase 7" },
  { id: "answers-v8-phase7-extended", label: "Workflow · Holdout v8 after Phase 7, first run" },
  { id: "answers-v8-final-extended", label: "Workflow · Holdout v8 after the label fix" },
  { id: "answers-v7-phase8-extended", label: "Workflow · Stress v7 after Phase 8" },
  { id: "answers-v8-phase8-extended", label: "Workflow · v8 after Phase 8" },
  { id: "answers-v9-baseline-extended", label: "Workflow · Holdout v9 before Phase 8" },
  { id: "answers-v9-phase8-extended", label: "Workflow · Holdout v9 after Phase 8" },
  { id: "tools-v1", label: "Tool selection · Dataset v1" },
  { id: "tools-v2", label: "Tool selection · Validation v2" },
  { id: "tools-v3", label: "Tool selection · Native v3" },
  { id: "tools-v3-structured", label: "Tool selection · Structured v3" },
  { id: "tools-v4", label: "Tool selection · Native v4" },
  { id: "tools-v4-structured", label: "Tool selection · Structured v4" },
  { id: "tools-v4-examples", label: "Tool selection · With examples v4" },
  { id: "tools-v5", label: "Tool selection · Native v5" },
  { id: "tools-v5-intent", label: "Tool selection · Intent first v5" },
  { id: "tools-v5-references", label: "Tool selection · Python filenames v5" },
  { id: "tools-v6-references", label: "Tool selection · Python filenames v6" },
  { id: "tools-v6-capabilities", label: "Tool selection · Capabilities v6" },
  { id: "tools-v7-references", label: "Tool selection · Python filenames v7" },
  { id: "tools-v7-capabilities", label: "Tool selection · Capabilities v7" },
  { id: "tools-v8-capabilities", label: "Tool selection · Capabilities v8" },
  { id: "tools-v8-guarded", label: "Tool selection · Guarded v8" },
  { id: "tools-v9-capabilities", label: "Tool selection · Capabilities v9" },
  { id: "tools-v9-guarded", label: "Tool selection · Guarded v9" },
  { id: "tools-v9-categories", label: "Tool selection · Three intents v9" },
  { id: "tools-v10-guarded", label: "Tool selection · Guarded v10" },
  { id: "tools-v10-categories", label: "Tool selection · Three intents v10" },
  { id: "tools-v11-categories", label: "Tool selection · Three intents v11" },
  { id: "tools-v11-scoped", label: "Tool selection · Indexed sources v11" },
  { id: "tools-v12-scoped", label: "Tool selection · Indexed sources v12" },
  { id: "tools-v12-contextual", label: "Tool selection · Quoted examples v12" },
  { id: "tools-dev-examples", label: "Development · With examples" },
  { id: "tools-dev-intent", label: "Development · Intent first" },
  { id: "tools-dev-references", label: "Development · Python filenames" },
];

const percentage = new Intl.NumberFormat(undefined, { style: "percent", maximumFractionDigits: 1 });
const decimal = new Intl.NumberFormat(undefined, { maximumFractionDigits: 3 });
const milliseconds = new Intl.NumberFormat(undefined, { maximumFractionDigits: 2 });
const rate = (value: number | null) => value === null ? "Unavailable" : percentage.format(value);

function readableId(id: string) {
  const words = id.replaceAll("-", " ");
  return words.charAt(0).toUpperCase() + words.slice(1);
}

function RetrievalResults({ data }: { data: RetrievalReport }) {
  const methods = Object.keys(data.results);
  const [method, setMethod] = useState(methods.includes("reranked") ? "reranked" : methods[0]);

  return (
    <>
      <section className="sources benchmark-panel" aria-labelledby="retrieval-heading">
        <div className="sources-header">
          <h2 id="retrieval-heading">Retrieval comparison</h2>
          <span className="benchmark-context">{data.answerable_questions} answerable questions</span>
        </div>
        <div className="benchmark-table-scroll" tabIndex={0} role="region" aria-label="Retrieval metrics">
          <table className="benchmark-table retrieval-table">
            <thead>
              <tr><th scope="col">Search method</th><th scope="col">Recall@{data.k}</th><th scope="col">Precision@{data.k}</th><th scope="col">MRR@{data.k}</th><th scope="col">Median latency</th></tr>
            </thead>
            <tbody>
              {Object.entries(data.results).map(([name, scores]) => (
                <tr key={name}>
                  <th scope="row">{readableId(name)}</th>
                  <td>
                    <span className="recall-cell">
                      <span className="recall-track" aria-hidden="true">
                        <span style={{ width: `${scores.recall_at_k * 100}%` }} />
                      </span>
                      {rate(scores.recall_at_k)}
                    </span>
                  </td>
                  <td>{rate(scores.precision_at_k)}</td>
                  <td>{decimal.format(scores.mrr_at_k)}</td>
                  <td>{milliseconds.format(scores.median_latency_ms)} ms</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section className="sources benchmark-panel" aria-labelledby="ranks-heading">
        <div className="sources-header benchmark-section-header">
          <h2 id="ranks-heading">Question rankings</h2>
          <label className="benchmark-select">Search method
            <select value={method} onChange={(event) => setMethod(event.target.value)}>
              {methods.map((name) => <option value={name} key={name}>{readableId(name)}</option>)}
            </select>
          </label>
        </div>
        <div className="benchmark-table-scroll" tabIndex={0} role="region" aria-label="Question rankings table">
          <table className="benchmark-table rankings-table">
            <thead>
              <tr><th scope="col">Case</th><th scope="col">Relevant ranks</th><th scope="col">Recall@{data.k}</th></tr>
            </thead>
            <tbody>
              {data.results[method].cases.map((row) => (
                <tr key={row.id}>
                  <th scope="row">{readableId(row.id)}</th>
                  <td>{row.relevant_ranks.length ? row.relevant_ranks.join(", ") : "No match"}</td>
                  <td>{rate(row.recall_at_k)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </>
  );
}

function AnswerResults({ data }: { data: AnswerReport }) {
  const [failedOnly, setFailedOnly] = useState(false);
  const [trial, setTrial] = useState("");
  const [group, setGroup] = useState("");
  const groups = [...new Set(data.cases.flatMap(row => row.group ? [row.group] : []))];
  const trials = [...new Set(data.cases.map((row) => row.run ?? 1))].sort((a, b) => a - b);
  const cases = data.cases.filter((row) =>
    (!failedOnly || !row.passed) && (!group || row.group === group) && (!trial || (row.run ?? 1) === Number(trial)),
  );
  const { summary } = data;

  return (
    <>
      <section className="sources benchmark-panel" aria-labelledby="quality-heading">
        <div className="sources-header">
          <h2 id="quality-heading">Answer quality</h2>
          <span className="benchmark-context">{data.ollama.model} · {data.repeats ?? 1} {(data.repeats ?? 1) === 1 ? "trial" : "trials"}</span>
        </div>
        <dl className="benchmark-metrics">
          <div><dt>Cases passed</dt><dd>{summary.passed} / {summary.questions}</dd></div>
          {summary.correct_routes !== undefined && (
            <div><dt>Correct routes</dt><dd>{summary.correct_routes} / {summary.questions}</dd></div>
          )}
          {summary.recall_at_k !== undefined && data.answer_passage_limit && (
            <div><dt>Retrieval recall@{data.answer_passage_limit}</dt><dd>{rate(summary.recall_at_k)}</dd></div>
          )}
          {summary.reciprocal_rank_at_k !== undefined && data.answer_passage_limit && (
            <div><dt>MRR@{data.answer_passage_limit}</dt><dd>{decimal.format(summary.reciprocal_rank_at_k)}</dd></div>
          )}
          <div><dt>Citation recall</dt><dd>{rate(summary.citation_recall)}</dd></div>
          <div><dt>Abstention accuracy</dt><dd>{rate(summary.abstention_accuracy)}</dd></div>
          <div><dt>Citation precision</dt><dd>{rate(summary.citation_precision)}</dd></div>
          <div><dt>Extractive faithfulness</dt><dd>{rate(summary.faithfulness)}</dd></div>
          <div><dt>Median latency</dt><dd>{milliseconds.format(summary.median_latency_ms)} ms</dd></div>
        </dl>
      </section>

      <section className="sources benchmark-panel" aria-labelledby="answer-cases-heading">
        <div className="sources-header benchmark-section-header">
          <h2 id="answer-cases-heading">Answer cases</h2>
          <div className="benchmark-filters">
            {groups.length > 0 && <label className="benchmark-select">Case group
              <select value={group} onChange={(event) => setGroup(event.target.value)}>
                <option value="">All groups</option>
                {groups.map(name => {
                  const subset = data.cases.filter(row => row.group === name);
                  return <option value={name} key={name}>{readableId(name)} ({subset.filter(row => row.passed).length}/{subset.length})</option>;
                })}
              </select>
            </label>}
            {trials.length > 1 && <label className="benchmark-select">Trial
              <select value={trial} onChange={(event) => setTrial(event.target.value)}>
                <option value="">All trials</option>
                {trials.map((run) => <option value={run} key={run}>Trial {run}</option>)}
              </select>
            </label>}
            <label className="benchmark-checkbox">
              <input type="checkbox" checked={failedOnly} onChange={(event) => setFailedOnly(event.target.checked)} />
              Failed only
            </label>
          </div>
        </div>
        {cases.length === 0 && <p className="catalog-note">No cases match these filters.</p>}
        <ul className="benchmark-case-list">
          {cases.map((row) => (
            <li key={`${row.run ?? 1}-${row.id}`}>
              <details>
                <summary>
                  <span className="benchmark-case-summary">
                    <strong>{readableId(row.id)}</strong>
                    <span className="benchmark-context">Trial {row.run ?? 1} · {milliseconds.format(row.latency_ms)} ms</span>
                    <span className={row.passed ? "case-pass" : "case-fail"}>{row.passed ? "Passed" : "Failed"}</span>
                  </span>
                </summary>
                <div className="benchmark-case-content">
                  <dl className="case-outcome">
                    {row.question && <div><dt>{row.blocked_location ? "Blocked question" : "Question sent"}</dt><dd>{row.question}</dd></div>}
                    {!row.passed && row.route_correct !== undefined && (
                      <div><dt>Failure stage</dt><dd>{!row.route_correct ? "Routing" : row.ranking?.relevant_ranks.length === 0 ? "Retrieval" : "Answer or citations"}</dd></div>
                    )}
                    {row.blocked_location && <div><dt>Declined before model call</dt><dd>{readableId(row.blocked_location)}</dd></div>}
                    {row.intent && <div><dt>Intent</dt><dd>{readableId(row.intent)}</dd></div>}
                    {row.expected_tool !== undefined && <div><dt>Expected tool</dt><dd>{row.expected_tool ?? "No call"}</dd></div>}
                    {row.actual_tool !== undefined && <div><dt>Actual tool</dt><dd>{row.actual_tool ?? "No call"}</dd></div>}
                    {row.tool_input && <div><dt>Tool input</dt><dd>{row.tool_input}</dd></div>}
                    {row.ranking && <div><dt>Expected passage rank</dt><dd>{row.ranking.relevant_ranks.join(", ") || "No match"}</dd></div>}
                    <div><dt>Expected</dt><dd>{readableId(row.expected_status)}</dd></div>
                    <div><dt>Actual</dt><dd>{readableId(row.response.status)}</dd></div>
                    <div><dt>Citations matched</dt><dd>{row.matched_citations} / {row.expected_citations}</dd></div>
                  </dl>
                  {row.response.answer && <p className="benchmark-answer">{row.response.answer}</p>}
                  {row.response.citations.length > 0 && (
                    <ol className="benchmark-citations">
                      {row.response.citations.map((citation) => (
                        <li key={citation.number}>
                          <span>{citation.chunk.source_id} · {sourceLocation(citation.chunk)}</span>
                          <blockquote>{citation.quote}</blockquote>
                        </li>
                      ))}
                    </ol>
                  )}
                </div>
              </details>
            </li>
          ))}
        </ul>
      </section>
    </>
  );
}

function ToolResults({ data }: { data: ToolReport }) {
  const planner = data.planner === "structured" ? "Structured experiment" : "Native tools";
  const [failedOnly, setFailedOnly] = useState(false);
  const [slowestFirst, setSlowestFirst] = useState(false);
  const { summary } = data;
  const cases = data.cases.filter((row) => !failedOnly || !row.passed);
  if (slowestFirst) cases.sort((a, b) => b.latency_ms - a.latency_ms);
  const scores = [
    ["Tool selection", summary.tool_selection],
    ["Correct arguments", summary.arguments],
    ["Abstention", summary.abstention],
  ] as const;
  const seconds = (ms: number) => `${(ms / 1000).toFixed(2)} s`;
  return (
    <>
      <section className="sources benchmark-panel" aria-labelledby="planner-heading">
        <div className="sources-header">
          <h2 id="planner-heading">Tool planner</h2>
          <span className="benchmark-context">
            {data.ollama.model} · {data.dataset} · {planner}
            {data.prompt_variant === "examples" && " with examples"}
            {data.prompt_variant === "intent" && " · Intent first"}
            {data.prompt_variant === "references" && " · Python filenames"}
            {data.prompt_variant === "capabilities" && " · Capabilities"}
            {data.prompt_variant === "guarded" && " · Guarded"}
            {data.prompt_variant === "categories" && " · Three intents"}
            {data.prompt_variant === "scoped" && " · Indexed sources"}
            {data.prompt_variant === "contextual" && " · Quoted examples"}
          </span>
        </div>
        <dl className="benchmark-metrics">
          <div><dt>Cases passed</dt><dd>{summary.overall.correct} / {summary.overall.total}</dd></div>
          {scores.map(([label, score]) => (
            <div key={label}><dt>{label} ({score.correct}/{score.total})</dt><dd>{rate(score.accuracy)}</dd></div>
          ))}
          {(data.prompt_variant === "scoped" || data.prompt_variant === "contextual") && (
            <div><dt>Skipped model calls</dt><dd>{data.cases.filter(row => row.blocked_location).length} / {data.cases.length}</dd></div>
          )}
          {summary.intent && (
            <div><dt>Correct intent</dt><dd>{summary.intent.correct} / {summary.intent.total}</dd></div>
          )}
          {summary.pairs && (
            <div><dt>Both requests correct</dt><dd>{summary.pairs.correct} / {summary.pairs.total} pairs</dd></div>
          )}
          <div><dt>Median latency</dt><dd>{seconds(summary.median_latency_ms)}</dd></div>
          <div><dt>Slowest request</dt><dd>{seconds(summary.max_latency_ms)}</dd></div>
        </dl>
      </section>
      <section className="sources benchmark-panel" aria-labelledby="decisions-heading">
        <div className="sources-header benchmark-section-header">
          <h2 id="decisions-heading">Planner decisions</h2>
          <div className="benchmark-filters">
            <label className="benchmark-checkbox">
              <input type="checkbox" checked={slowestFirst} onChange={(e) => setSlowestFirst(e.target.checked)} />
              Slowest first
            </label>
            <label className="benchmark-checkbox">
              <input type="checkbox" checked={failedOnly} onChange={(e) => setFailedOnly(e.target.checked)} />
              Failed only
            </label>
          </div>
        </div>
        {cases.length === 0 && <p className="catalog-note">No cases match these filters.</p>}
        <ul className="benchmark-case-list">
          {cases.map((row) => (
            <li key={row.id}>
              <details>
                <summary>
                  <span className="benchmark-case-summary">
                    <strong>{row.question}</strong>
                    <span className="benchmark-context">{seconds(row.latency_ms)}</span>
                    <span className={row.passed ? "case-pass" : "case-fail"}>{row.passed ? "Passed" : "Failed"}</span>
                  </span>
                </summary>
                <div className="benchmark-case-content">
                  <dl className="case-outcome">
                    <div><dt>Expected</dt><dd>{row.expected_tool ?? "No call"}</dd></div>
                    <div><dt>Actual</dt><dd>{row.actual_tool ?? "No call"}</dd></div>
                    {row.expected_intent && <div><dt>Expected intent</dt><dd>{row.expected_intent}</dd></div>}
                    {row.masked_example && <div><dt>Example location</dt><dd>Masked before model call</dd></div>}
                    {row.blocked_location && <div><dt>Declined before model call</dt><dd>{row.blocked_location === "local" ? "Local file" : "External source"}</dd></div>}
                    {row.predicted_intent !== undefined && <div><dt>Model intent</dt><dd>{row.predicted_intent ?? "Unavailable"}</dd></div>}
                    {row.required_terms && <div><dt>Required terms</dt><dd>{row.required_terms.join(", ")}</dd></div>}
                    {row.source_id && <div><dt>Expected ID</dt><dd>{row.source_id}</dd></div>}
                    {row.arguments && <div><dt>Tool input</dt><dd>{row.arguments.query ?? row.arguments.source_id}</dd></div>}
                    <div><dt>Generated tokens</dt><dd>{row.completion.eval_count ?? "Unavailable"}</dd></div>
                    <div><dt>Finish reason</dt><dd>{row.completion.done_reason ?? "Unavailable"}</dd></div>
                  </dl>
                </div>
              </details>
            </li>
          ))}
        </ul>
      </section>
    </>
  );
}

function ReportSettings({ report }: { report: EvaluationReport }) {
  if (report.kind === "tools") {
    const { data } = report;
    return (
      <details className="benchmark-settings">
        <summary>Report settings</summary>
        <dl>
          <div><dt>Dataset</dt><dd>{data.dataset} · {data.dataset_sha256}</dd></div>
          <div><dt>Planner</dt><dd>{data.ollama.model} · Ollama {data.ollama.version}</dd></div>
          <div><dt>Timing</dt><dd>Tool selection and argument validation after warm-up</dd></div>
        </dl>
      </details>
    );
  }
  const data = report.data;
  return (
    <details className="sources benchmark-settings">
      <summary>Report settings</summary>
      <dl>
        <div><dt>Dataset</dt><dd>v{data.dataset_version} · {data.dataset_sha256}</dd></div>
        <div><dt>Embeddings</dt><dd>{data.embedding_model.id} · {data.embedding_model.revision}</dd></div>
        <div><dt>Reranker</dt><dd>{data.reranker_model.id} · {data.reranker_model.revision}</dd></div>
        <div><dt>Database</dt><dd>PostgreSQL {data.postgres} · pgvector {data.pgvector}</dd></div>
        <div><dt>Repeats</dt><dd>{data.repeats ?? 1}</dd></div>
        {report.kind === "answers" && (
          <div><dt>Answer model</dt><dd>{report.data.ollama.model} · Ollama {report.data.ollama.version}</dd></div>
        )}
      </dl>
    </details>
  );
}

type LoadState = { kind: "loading" } | { kind: "ready"; report: EvaluationReport } | { kind: "error"; message: string };

export function Evaluation() {
  const [selected, setSelected] = useState(bundledReports[0].id);
  const [loaded, setLoaded] = useState<LoadState>({ kind: "loading" });
  const [imported, setImported] = useState<{ name: string; report: EvaluationReport; number: number }>();
  const [importError, setImportError] = useState("");
  const [attempt, setAttempt] = useState(0);
  const importRequest = useRef(0);

  useEffect(() => {
    if (selected === "imported") {
      return;
    }
    const request = new AbortController();
    setLoaded({ kind: "loading" });
    async function load() {
      try {
        const response = await fetch(`/evaluation/${selected}.json`, { signal: request.signal });
        if (!response.ok) {
          throw new Error("Couldn’t load this benchmark report.");
        }
        const report = parseReport(await response.json());
        if (!request.signal.aborted) {
          setLoaded({ kind: "ready", report });
        }
      } catch {
        if (!request.signal.aborted) {
          setLoaded({ kind: "error", message: "Couldn’t load this benchmark report." });
        }
      }
    }
    void load();
    return () => request.abort();
  }, [selected, attempt]);

  async function importReport(file: File) {
    const request = ++importRequest.current;
    setImportError("");
    try {
      const report = parseReport(JSON.parse(await file.text()));
      if (request === importRequest.current) {
        setImported({ name: file.name, report, number: request });
        setSelected("imported");
      }
    } catch (error) {
      if (request === importRequest.current) {
        setImportError(error instanceof SyntaxError
          ? "This file isn’t valid JSON."
          : error instanceof Error ? error.message : "Couldn’t read this report.");
      }
    }
  }

  const report = selected === "imported" ? imported?.report : loaded.kind === "ready" ? loaded.report : undefined;

  return (
    <main className="shell workspace">
      <div className="workspace-title">
        <h1>Evaluation</h1>
        <p>Browse retrieval performance, answer quality, and tool selection.</p>
      </div>
      <div className="benchmark-toolbar">
        <label className="benchmark-select">Report
          <select value={selected} onChange={(event) => {
            importRequest.current += 1;
            setSelected(event.target.value);
            if (event.target.value !== "imported") setLoaded({ kind: "loading" });
            setImportError("");
          }}>
            {bundledReports.map((item) => <option value={item.id} key={item.id}>{item.label}</option>)}
            {imported && <option value="imported">{imported.name}</option>}
          </select>
        </label>
        <label className="secondary-button report-file">
          Open JSON report
          <input
            type="file"
            accept=".json,application/json"
            className="visually-hidden"
            onChange={(event) => {
              const file = event.target.files?.[0];
              if (file) void importReport(file);
              event.target.value = "";
            }}
          />
        </label>
      </div>
      {importError && <p className="upload-error" role="alert">{importError}</p>}
      {selected !== "imported" && loaded.kind === "loading" && <p role="status">Loading report…</p>}
      {selected !== "imported" && loaded.kind === "error" && (
        <div className="benchmark-load-error" role="alert">
          <p>{loaded.message}</p>
          <button type="button" className="secondary-button" onClick={() => setAttempt((value) => value + 1)}>Retry report</button>
        </div>
      )}
      {report && (
        <div className="benchmark-results" key={selected === "imported" ? imported?.number : selected}>
          {report.kind === "retrieval" && <RetrievalResults data={report.data} />}
          {report.kind === "answers" && <AnswerResults data={report.data} />}
          {report.kind === "tools" && <ToolResults data={report.data} />}
          <ReportSettings report={report} />
        </div>
      )}
    </main>
  );
}
