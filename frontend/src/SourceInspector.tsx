import { useEffect, useRef } from "react";
import { sourceLocation } from "./answer";
import type { Citation } from "./answer";

export function SourceInspector({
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
