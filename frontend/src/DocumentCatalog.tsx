import { useEffect, useRef, useState } from "react";
import { isRecord, requestJson } from "./api";

type CatalogPage = { source_ids: string[]; next_after: string | null };

function isCatalogPage(value: unknown): value is CatalogPage {
  return (
    isRecord(value) &&
    Array.isArray(value.source_ids) &&
    value.source_ids.every((id) => typeof id === "string") &&
    (value.next_after === null || typeof value.next_after === "string")
  );
}

async function fetchPage(after: string | null, signal: AbortSignal): Promise<CatalogPage> {
  const query = after ? `?${new URLSearchParams({ after })}` : "";
  const data = await requestJson(
    `/api/ingestion/documents/catalog${query}`,
    { signal },
    "Atlas couldn’t load the indexed documents. Try again.",
  );
  if (!isCatalogPage(data)) {
    throw new Error("Atlas returned an unexpected document list.");
  }
  return data;
}

export function DocumentCatalog({
  selected,
  disabled,
  onSelect,
}: {
  selected?: string;
  disabled: boolean;
  onSelect: (sourceId: string) => void;
}) {
  const [page, setPage] = useState<CatalogPage>();
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const controller = useRef<AbortController>(null);

  async function load(after: string | null, signal: AbortSignal) {
    setLoading(true);
    setError("");
    try {
      const next = await fetchPage(after, signal);
      if (!signal.aborted) {
        setPage((current) => ({
          source_ids: [...(after ? current?.source_ids ?? [] : []), ...next.source_ids],
          next_after: next.next_after,
        }));
      }
    } catch (problem) {
      if (!signal.aborted) {
        setError(problem instanceof Error ? problem.message : "Couldn’t load the document list.");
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
      void load(page?.next_after ?? null, controller.current.signal);
    }
  }

  return (
    <section className="sources document-catalog" aria-labelledby="catalog-heading">
      <div className="sources-header"><h2 id="catalog-heading">Indexed documents</h2></div>
      {page?.source_ids.length ? (
        <ul className="source-list">
          {page.source_ids.map((sourceId) => (
            <li key={sourceId}>
              <button
                type="button"
                className="source-button"
                aria-controls="document-passages"
                aria-pressed={selected === sourceId}
                disabled={disabled}
                onClick={() => onSelect(sourceId)}
              >
                <span>{sourceId}</span><span className="source-arrow" aria-hidden="true">→</span>
              </button>
            </li>
          ))}
        </ul>
      ) : page && <p className="catalog-note">No documents indexed yet.</p>}
      {loading && <p className="catalog-note" role="status">Loading documents…</p>}
      {error && <p className="catalog-note upload-error" role="alert">{error}</p>}
      {(error || page?.next_after) && (
        <div className="catalog-actions">
          <button type="button" className="secondary-button" disabled={loading} onClick={loadMore}>
            {error ? "Retry document list" : "Load more documents"}
          </button>
        </div>
      )}
    </section>
  );
}
