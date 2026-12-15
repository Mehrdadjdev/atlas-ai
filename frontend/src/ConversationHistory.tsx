import { useEffect, useRef, useState } from "react";
import { fetchHistory } from "./history";
import type { HistoryPage } from "./history";

const formatDate = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" });

export function ConversationHistory({
  selected,
  disabled,
  onSelect,
}: {
  selected?: number;
  disabled: boolean;
  onSelect: (id: number) => void;
}) {
  const [page, setPage] = useState<HistoryPage>();
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const controller = useRef<AbortController>(null);

  async function load(before: number | null, signal: AbortSignal) {
    setLoading(true);
    setError("");
    try {
      const next = await fetchHistory(before, signal);
      if (!signal.aborted) {
        setPage((current) => ({
          entries: [...(before === null ? [] : current?.entries ?? []), ...next.entries],
          next_before: next.next_before,
        }));
      }
    } catch (problem) {
      if (!signal.aborted) {
        setError(problem instanceof Error ? problem.message : "Couldn’t load conversation history.");
      }
    } finally {
      if (!signal.aborted) {
        setLoading(false);
      }
    }
  }

  useEffect(() => {
    const request = new AbortController();
    controller.current = request;
    void load(null, request.signal);
    return () => request.abort();
  }, []);

  function loadMore() {
    if (controller.current && !loading) {
      void load(page?.next_before ?? null, controller.current.signal);
    }
  }

  return (
    <aside className="sources conversation-history" aria-labelledby="history-heading">
      <div className="sources-header"><h2 id="history-heading">Conversation history</h2></div>
      {page?.entries.length ? (
        <ul className="source-list">
          {page.entries.map((entry) => (
            <li key={entry.id}>
              <button
                type="button"
                className="source-button"
                aria-controls="answer-region"
                aria-pressed={selected === entry.id}
                disabled={disabled}
                onClick={() => onSelect(entry.id)}
              >
                <span className="history-item">
                  <strong>{entry.question}</strong>
                  <time dateTime={entry.created_at}>{formatDate.format(new Date(entry.created_at))}</time>
                </span>
                <span className="source-arrow" aria-hidden="true">→</span>
              </button>
            </li>
          ))}
        </ul>
      ) : page && <p className="catalog-note">Your saved questions will appear here.</p>}
      {loading && <p className="catalog-note" role="status">Loading conversation history…</p>}
      {error && <p className="catalog-note upload-error" role="alert">{error}</p>}
      {(error || page?.next_before) && (
        <div className="catalog-actions">
          <button type="button" className="secondary-button" disabled={loading} onClick={loadMore}>
            {error ? "Retry history" : "Load older questions"}
          </button>
        </div>
      )}
    </aside>
  );
}
