import { useState } from "react";
import type { FormEvent } from "react";
import { setWorkspaceKey } from "./api";

export function WorkspaceAccess({ onSuccess }: { onSuccess: () => void }) {
  const [message, setMessage] = useState("");
  const [waiting, setWaiting] = useState(false);
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const key = String(new FormData(event.currentTarget).get("key")).trim();
    setWaiting(true);
    try {
      const response = await fetch("/api/session", {
        headers: { Authorization: `Bearer ${key}` }, redirect: "error", cache: "no-store",
      });
      if (!response.ok || !["reader", "editor"].includes((await response.json()).role)) {
        setMessage("Access denied. Check your workspace key.");
        return;
      }
      setWorkspaceKey(key);
      onSuccess();
    } catch {
      setMessage("Unable to reach the workspace.");
    } finally {
      setWaiting(false);
    }
  }
  return <main className="shell workspace">
    <div className="workspace-title">
      <h1>Unlock workspace</h1>
      <p>Your key stays in memory until you refresh or lock this page.</p>
    </div>
    <form className="composer" onSubmit={submit}>
      <label htmlFor="access-key">Workspace key</label>
      <input id="access-key" type="password" autoComplete="off" name="key" required />
      <button className="primary-button" disabled={waiting}>Unlock</button>
      {message && <p role="alert">{message}</p>}
    </form>
  </main>;
}
