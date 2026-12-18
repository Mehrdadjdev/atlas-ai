import { useState } from "react";
import type { FormEvent } from "react";
import { isAnswer } from "./answer";
import type { Answer, Citation } from "./answer";
import { isRecord, requestJson } from "./api";
import { SourceInspector } from "./SourceInspector";

type ToolTrace = {
  name: "search_index" | "read_indexed_document";
  input: string;
  passages: number;
};
type ToolResult = { answer: Answer; tool: ToolTrace | null };
type ToolState =
  | { kind: "idle" }
  | { kind: "loading" }
  | { kind: "ready"; result: ToolResult }
  | { kind: "error"; message: string };

const examples = [
  "What should I do before restarting the import worker for ATLAS402 and after it is healthy?",
  "According to demo/worker-recovery.md, what should I verify after resuming the import queue?",
];

function isToolTrace(value: unknown): value is ToolTrace {
  return (
    isRecord(value) &&
    (value.name === "search_index" || value.name === "read_indexed_document") &&
    typeof value.input === "string" &&
    typeof value.passages === "number" &&
    Number.isSafeInteger(value.passages) &&
    value.passages >= 0
  );
}

async function askWithTool(question: string): Promise<ToolResult> {
  const data = await requestJson(
    "/api/tools/answer",
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question, workflow: "support" }),
    },
    "Atlas couldn’t run the tool workflow. Try again.",
  );
  if (!isRecord(data) || !isAnswer(data.answer) || (data.tool !== null && !isToolTrace(data.tool))) {
    throw new Error("Atlas returned an unexpected tool response.");
  }
  return { answer: data.answer, tool: data.tool };
}

export function Tools() {
  const [question, setQuestion] = useState("");
  const [state, setState] = useState<ToolState>({ kind: "idle" });
  const [activeCitation, setActiveCitation] = useState<Citation>();
  const isLoading = state.kind === "loading";
  const result = state.kind === "ready" ? state.result : undefined;
  const citations = result?.answer.citations ?? [];

  async function submit(input: string) {
    const trimmed = input.trim();
    if (!trimmed || trimmed.length > 500 || isLoading) {
      return;
    }
    setQuestion(trimmed);
    setState({ kind: "loading" });
    setActiveCitation(undefined);
    try {
      setState({ kind: "ready", result: await askWithTool(trimmed) });
    } catch (error) {
      setState({
        kind: "error",
        message: error instanceof Error ? error.message : "The workflow failed. Try again.",
      });
    }
  }

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void submit(question);
  }

  function openCitation(citation: Citation) {
    setActiveCitation(citation);
    if (activeCitation === citation) {
      const heading = document.querySelector<HTMLElement>("#source-passage h3");
      heading?.focus({ preventScroll: true });
      heading?.scrollIntoView({ block: "nearest" });
    }
  }

  return (
    <main className="shell workspace">
      <div className="workspace-title">
        <h1>Document tools</h1>
        <p>Ask a question to see which indexed-document tool Atlas chooses and which passages it cites.</p>
      </div>
      <div className="workspace-grid">
        <div className="question-column">
          <form className="composer" aria-label="Ask with tools" onSubmit={handleSubmit}>
            <label htmlFor="tool-question">Your question</label>
            <textarea
              id="tool-question"
              rows={3}
              placeholder="Ask about an indexed runbook or name its source ID."
              value={question}
              maxLength={500}
              disabled={isLoading}
              onChange={(event) => setQuestion(event.target.value)}
            />
            <div className="composer-footer upload-footer">
              <button type="submit" className="primary-button" disabled={!question.trim() || isLoading}>
                {isLoading ? "Running…" : "Run workflow"} <span aria-hidden="true">↑</span>
              </button>
            </div>
          </form>

          {state.kind === "idle" && (
            <section className="examples" aria-labelledby="tool-examples-heading">
              <h2 id="tool-examples-heading">Try a demo question</h2>
              <ul>
                {examples.map((example) => (
                  <li key={example}>
                    <button type="button" onClick={() => void submit(example)}>
                      <span>{example}</span><span aria-hidden="true">↗</span>
                    </button>
                  </li>
                ))}
              </ul>
            </section>
          )}

          {isLoading && <section className="answer"><p role="status">Choosing a document tool…</p></section>}
          {state.kind === "error" && (
            <section className="answer error" role="alert">
              <h2>Couldn’t run the workflow</h2>
              <p>{state.message}</p>
            </section>
          )}
          {result && (
            <section className="answer" aria-labelledby="tool-answer-heading">
              <h2 id="tool-answer-heading">Answer</h2>
              {result.answer.status === "abstained" ? (
                <p role="status">Atlas couldn’t find enough evidence in the indexed documents to answer.</p>
              ) : (
                <>
                  <p className="visually-hidden" role="status">Answer ready with {citations.length} citations.</p>
                  {citations.map((citation) => (
                    <p className="answer-excerpt" key={citation.number}>
                      {citation.quote}{" "}
                      <button
                        type="button"
                        className="inline-citation"
                        aria-label={`Open citation ${citation.number}`}
                        aria-controls="source-passage"
                        aria-pressed={activeCitation?.number === citation.number}
                        onClick={() => openCitation(citation)}
                      >
                        [{citation.number}]
                      </button>
                    </p>
                  ))}
                </>
              )}
            </section>
          )}
        </div>
        <div className="ask-sidebar">
          <aside className="sources" aria-labelledby="tool-heading">
            <div className="sources-header"><h2 id="tool-heading">Tool access</h2></div>
            <dl className="tool-access">
              <div><dt>Search index</dt><dd>Find matching passages in indexed documents.</dd></div>
              <div><dt>Read indexed document</dt><dd>Rank passages within the exact source ID.</dd></div>
            </dl>
            <p className="tool-note">
              Atlas can make one read-only call per question and return up to four passages from this workspace’s index.
            </p>
            {result && (
              <div className="tool-trace" aria-label="Tool activity">
                {result.tool ? (
                  <>
                    <strong>{result.tool.name === "search_index" ? "Searched index" : "Read indexed document"}</strong>
                    <p>{result.tool.input}</p>
                    <p>{result.tool.passages} {result.tool.passages === 1 ? "passage" : "passages"} returned</p>
                  </>
                ) : <p>No tool was called.</p>}
              </div>
            )}
          </aside>
          <SourceInspector citations={citations} activeCitation={activeCitation} onSelect={openCitation} />
        </div>
      </div>
    </main>
  );
}
