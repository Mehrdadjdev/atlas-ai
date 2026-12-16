import { useEffect, useRef, useState } from "react";
import type { FormEvent, KeyboardEvent } from "react";
import { sourceLocation } from "./answer";
import type { Citation } from "./answer";
import { Documents } from "./Documents";
import { Evaluation } from "./Evaluation";
import { ConversationHistory } from "./ConversationHistory";
import { openHistoryEntry, submitQuestion } from "./history";
import type { HistoryEntry } from "./history";

const exampleQuestions = [
  "What should I do before restarting the import worker for ATLAS402 and after it is healthy?",
  "What is the support team's phone number?",
];

type RequestState =
  | { kind: "idle" }
  | { kind: "loading"; action: "ask" | "reopen" }
  | { kind: "complete"; entry: HistoryEntry }
  | { kind: "error"; message: string };

function SourceInspector({
  citations,
  activeCitation,
  onSelect,
}: {
  citations: Citation[];
  activeCitation: Citation | undefined;
  onSelect: (citation: Citation) => void;
}) {
  const passageHeading = useRef<HTMLHeadingElement>(null);

  useEffect(() => {
    if (activeCitation) {
      passageHeading.current?.focus({ preventScroll: true });
      passageHeading.current?.scrollIntoView({ block: "nearest" });
    }
  }, [activeCitation]);

  const matchStart = activeCitation?.chunk.text.indexOf(activeCitation.quote);

  return (
    <aside className="sources" aria-labelledby="sources-heading">
      <div className="sources-header">
        <h2 id="sources-heading">Sources</h2>
        {citations.length > 0 && <span className="source-count">{citations.length}</span>}
      </div>
      {citations.length > 0 && (
        <ul className="source-list">
          {citations.map((citation) => (
            <li key={citation.number}>
              <button
                type="button"
                className="source-button"
                aria-controls="source-passage"
                aria-pressed={activeCitation?.number === citation.number}
                onClick={() => onSelect(citation)}
              >
                <span className="reference-number" aria-hidden="true">{citation.number}</span>
                <span className="source-button-label">
                  <strong>{citation.chunk.source_id.split("/").at(-1)}</strong>
                  <span>{sourceLocation(citation.chunk)}</span>
                </span>
                <span className="source-arrow" aria-hidden="true">→</span>
              </button>
            </li>
          ))}
        </ul>
      )}
      <div id="source-passage">
        {activeCitation && matchStart !== undefined ? (
          <section className="passage">
            <h3 ref={passageHeading} tabIndex={-1}>Source passage</h3>
            <p className="passage-location">
              <span>{activeCitation.chunk.source_id}</span>
              <span>{sourceLocation(activeCitation.chunk)}</span>
            </p>
            <blockquote>
              {activeCitation.chunk.text.slice(0, matchStart)}
              <mark>{activeCitation.quote}</mark>
              {activeCitation.chunk.text.slice(matchStart + activeCitation.quote.length)}
            </blockquote>
          </section>
        ) : (
          <div className="sources-empty">
            <span className="document-icon" aria-hidden="true" />
            <p>
              {citations.length > 0
                ? "Select a citation to read its source passage."
                : "Citations will appear here when an answer includes sources."}
            </p>
          </div>
        )}
      </div>
    </aside>
  );
}

function AskAtlas() {
  const [question, setQuestion] = useState("");
  const [state, setState] = useState<RequestState>({ kind: "idle" });
  const [activeCitation, setActiveCitation] = useState<Citation>();
  const [historyVersion, setHistoryVersion] = useState(0);
  const heading = useRef<HTMLHeadingElement>(null);
  const focusSavedAnswer = useRef(false);
  const isLoading = state.kind === "loading";
  const entry = state.kind === "complete" ? state.entry : undefined;
  const citations = entry?.result.citations ?? [];

  useEffect(() => {
    if (entry && focusSavedAnswer.current) {
      focusSavedAnswer.current = false;
      heading.current?.focus();
    }
  }, [entry]);

  async function submit(input: string) {
    const trimmed = input.trim();
    if (!trimmed || isLoading) {
      return;
    }
    setQuestion(trimmed);
    setActiveCitation(undefined);
    setState({ kind: "loading", action: "ask" });
    try {
      const saved = await submitQuestion(trimmed);
      setState({ kind: "complete", entry: saved });
      setHistoryVersion((version) => version + 1);
    } catch (error) {
      setState({
        kind: "error",
        message: error instanceof Error ? error.message : "Something went wrong. Try again.",
      });
    }
  }

  async function reopen(id: number) {
    if (isLoading || entry?.id === id) {
      return;
    }
    setActiveCitation(undefined);
    setState({ kind: "loading", action: "reopen" });
    try {
      const saved = await openHistoryEntry(id);
      setQuestion(saved.question);
      focusSavedAnswer.current = true;
      setState({ kind: "complete", entry: saved });
    } catch (error) {
      setState({
        kind: "error",
        message: error instanceof Error ? error.message : "Couldn’t open this saved answer.",
      });
    }
  }

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void submit(question);
  }

  function handleShortcut(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && (event.metaKey || event.ctrlKey)) {
      event.preventDefault();
      void submit(question);
    }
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
        <h1>Ask Atlas</h1>
        <p>Find answers in your technical documents and check the passages behind them.</p>
      </div>

      <div className="workspace-grid">
        <div className="question-column">
          <form className="composer" onSubmit={handleSubmit} aria-label="Ask Atlas">
            <label htmlFor="question">Your question</label>
            <textarea
              id="question"
              rows={3}
              placeholder="What does the runbook recommend?"
              value={question}
              onChange={(event) => setQuestion(event.target.value)}
              onKeyDown={handleShortcut}
              disabled={isLoading}
            />
            <div className="composer-footer">
              <span className="shortcut"><kbd>⌘</kbd> or <kbd>Ctrl</kbd> + <kbd>Enter</kbd></span>
              <button className="primary-button" disabled={!question.trim() || isLoading}>
                {state.kind === "loading" && state.action === "ask" ? "Asking…" : "Ask Atlas"} <span aria-hidden="true">↑</span>
              </button>
            </div>
          </form>

          {state.kind === "idle" && (
            <section className="examples" aria-labelledby="examples-heading">
              <h2 id="examples-heading">Try a demo question</h2>
              <ul>
                {exampleQuestions.map((example) => (
                  <li key={example}>
                    <button type="button" onClick={() => void submit(example)}>
                      <span>{example}</span><span aria-hidden="true">↗</span>
                    </button>
                  </li>
                ))}
              </ul>
            </section>
          )}

          <div className="answer-region" id="answer-region">
            {state.kind === "loading" && (
              <section className="answer" aria-busy="true">
                <h2>Answer</h2>
                <p role="status">{state.action === "ask" ? "Looking for relevant passages…" : "Opening saved answer…"}</p>
                <div className="loading-lines" aria-hidden="true"><span /><span /></div>
              </section>
            )}
            {state.kind === "error" && (
              <section className="answer error" role="alert">
                <h2>Couldn’t load the answer</h2>
                <p>{state.message}</p>
              </section>
            )}
            {entry && (
              <section className="answer" aria-labelledby="answer-heading">
                <h2 id="answer-heading" ref={heading} tabIndex={-1}>Answer</h2>
                {entry.result.status === "abstained" ? (
                  <p role="status">Atlas couldn’t find enough evidence in the documents to answer this question.</p>
                ) : (
                  <>
                    <p className="visually-hidden" role="status">
                      Answer ready with {citations.length} {citations.length === 1 ? "citation" : "citations"}.
                    </p>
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
        </div>
        <div className="ask-sidebar">
          <SourceInspector citations={citations} activeCitation={activeCitation} onSelect={openCitation} />
          <ConversationHistory
            key={historyVersion}
            selected={entry?.id}
            disabled={isLoading}
            onSelect={(id) => void reopen(id)}
          />
        </div>
      </div>
    </main>
  );
}

export function App() {
  const path = window.location.pathname.replace(/\/$/, "");
  const isDocuments = path === "/documents";
  const isEvaluation = path === "/evaluation";

  useEffect(() => {
    document.title = `${isEvaluation ? "Evaluation" : isDocuments ? "Documents" : "Ask Atlas"} · Atlas AI`;
  }, [isDocuments, isEvaluation]);

  return (
    <>
      <header className="masthead">
        <div className="shell masthead-inner">
          <span className="brand-mark" aria-hidden="true"><i /><i /><i /></span>
          <span className="brand-name">Atlas AI</span>
          <nav className="workspace-nav" aria-label="Workspace">
            <a href="/" aria-current={isDocuments || isEvaluation ? undefined : "page"}>Ask</a>
            <a href="/documents" aria-current={isDocuments ? "page" : undefined}>Documents</a>
            <a href="/evaluation" aria-current={isEvaluation ? "page" : undefined}>Evaluation</a>
          </nav>
        </div>
      </header>
      {isEvaluation ? <Evaluation /> : isDocuments ? <Documents /> : <AskAtlas />}
    </>
  );
}
