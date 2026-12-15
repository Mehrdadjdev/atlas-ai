import { useState } from "react";
import type { FormEvent } from "react";
import { isSourcePassage, sourceLocation } from "./answer";
import type { SourcePassage } from "./answer";
import { isRecord, requestJson } from "./api";

const fileTypes = ".pdf,.md,.txt";
const maxUploadBytes = 5 * 1024 * 1024;

type IndexedDocument = { source_id: string; chunks: SourcePassage[] };
type UploadState =
  | { kind: "idle" }
  | { kind: "uploading" }
  | { kind: "indexed"; document: IndexedDocument }
  | { kind: "error"; message: string };

function isIndexedDocument(value: unknown): value is IndexedDocument {
  return (
    isRecord(value) &&
    typeof value.source_id === "string" &&
    Array.isArray(value.chunks) &&
    value.chunks.length > 0 &&
    value.chunks.every((chunk) => isSourcePassage(chunk) && chunk.source_id === value.source_id)
  );
}

function validateFile(file: File): string | undefined {
  if (!/\.(pdf|md|txt)$/i.test(file.name)) {
    return "Choose a PDF, Markdown, or plain-text file.";
  }
  if (file.size === 0) {
    return "This file is empty. Choose a file with content.";
  }
  if (file.size >= maxUploadBytes) {
    return "Choose a file smaller than 5 MiB.";
  }
}

export function Documents() {
  const [file, setFile] = useState<File>();
  const [state, setState] = useState<UploadState>({ kind: "idle" });
  const fileError = file && validateFile(file);
  const isUploading = state.kind === "uploading";
  const indexed = state.kind === "indexed" ? state.document : undefined;

  async function upload(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!file || fileError || isUploading) {
      return;
    }

    const form = event.currentTarget;
    const body = new FormData(form);
    const sourceId = String(body.get("source_id") ?? "").trim();
    if (sourceId) {
      body.set("source_id", sourceId);
    } else {
      body.delete("source_id");
    }

    setState({ kind: "uploading" });
    try {
      const result = await requestJson(
        "/api/ingestion/documents",
        { method: "POST", body },
        "Atlas couldn’t index the document. Check that the local API is running, then try again.",
      );
      if (!isIndexedDocument(result)) {
        throw new Error("Atlas returned an unexpected upload response. Check whether the document was saved before retrying.");
      }
      form.reset();
      setFile(undefined);
      setState({ kind: "indexed", document: result });
    } catch (error) {
      setState({
        kind: "error",
        message: error instanceof Error ? error.message : "Something went wrong. Try again.",
      });
    }
  }

  return (
    <main className="shell workspace">
      <div className="workspace-title">
        <h1>Documents</h1>
        <p>Upload a source so Atlas can find and cite its passages in answers.</p>
      </div>
      <div className="workspace-grid">
        <form className="composer upload-form" onSubmit={upload} aria-label="Upload a document">
          <div className="upload-field">
            <label htmlFor="document-file">File</label>
            <p id="file-help">PDF, Markdown, or plain text. The upload request can be up to 5 MiB.</p>
            <input
              id="document-file"
              name="file"
              type="file"
              accept={fileTypes}
              aria-describedby={fileError ? "file-help file-error" : "file-help"}
              aria-invalid={Boolean(fileError)}
              disabled={isUploading}
              onChange={(event) => {
                setFile(event.target.files?.[0]);
                setState({ kind: "idle" });
              }}
            />
            {fileError && <p className="upload-error" id="file-error" role="alert">{fileError}</p>}
          </div>
          <div className="upload-field">
            <label htmlFor="document-source-id">Source ID <span>(optional)</span></label>
            <input
              id="document-source-id"
              name="source_id"
              type="text"
              placeholder="runbooks/worker-recovery.md"
              aria-describedby="source-id-help"
              disabled={isUploading}
            />
            <p id="source-id-help">Atlas uses the filename by default. Choose a different ID for files with the same name.</p>
          </div>
          {state.kind === "error" && (
            <p className="upload-error" role="alert">{state.message}</p>
          )}
          <div className="composer-footer upload-footer">
            <button type="submit" className="primary-button" disabled={!file || Boolean(fileError) || isUploading}>
              {isUploading ? "Indexing…" : "Index document"}
            </button>
          </div>
        </form>

        <aside className="sources" aria-labelledby="indexed-heading">
          <div className="sources-header">
            <h2 id="indexed-heading">Indexed document</h2>
          </div>
          {indexed ? (
            <>
              <div className="indexed-summary" role="status">
                <strong>{indexed.source_id}</strong>
                <p>{indexed.chunks.length} {indexed.chunks.length === 1 ? "passage" : "passages"} indexed</p>
              </div>
              <ul className="indexed-passages">
                {indexed.chunks.map((chunk, index) => (
                  <li key={index}>
                    <details>
                      <summary>Passage {index + 1} <span>{sourceLocation(chunk)}</span></summary>
                      <p>{chunk.text}</p>
                    </details>
                  </li>
                ))}
              </ul>
              <div className="indexed-next"><a href="/">Ask Atlas a question <span aria-hidden="true">→</span></a></div>
            </>
          ) : (
            <div className="sources-empty">
              <span className="document-icon" aria-hidden="true" />
              <p role="status">
                {isUploading
                  ? "Extracting and indexing passages…"
                  : "Upload a file to see its source ID and indexed passages."}
              </p>
            </div>
          )}
        </aside>
      </div>
    </main>
  );
}
