export function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

let accessKey = "";
export function setWorkspaceKey(key: string) {
  accessKey = key;
}

export async function requestJson(
  path: string,
  options: RequestInit,
  fallbackMessage: string,
): Promise<unknown> {
  let response: Response;
  try {
    const headers = new Headers(options.headers);
    if (accessKey) headers.set("Authorization", `Bearer ${accessKey}`);
    response = await fetch(path, { ...options, headers, redirect: "error", mode: "same-origin" });
    if (response.status === 401) {
      accessKey = "";
      window.dispatchEvent(new Event("atlas-locked"));
    }
  } catch {
    throw new Error("Atlas is unreachable. Check that the local API is running, then try again.");
  }

  const data: unknown = await response.json().catch(() => undefined);
  if (!response.ok) {
    const detail = isRecord(data) ? data.detail : undefined;
    throw new Error(typeof detail === "string" ? detail : fallbackMessage);
  }
  return data;
}
