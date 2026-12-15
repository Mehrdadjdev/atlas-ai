export function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

export async function requestJson(
  path: string,
  options: RequestInit,
  fallbackMessage: string,
): Promise<unknown> {
  let response: Response;
  try {
    response = await fetch(path, options);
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
