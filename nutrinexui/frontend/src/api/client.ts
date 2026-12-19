import type { InputQuality } from "./types";

export const API_BASE: string = import.meta.env.VITE_API_BASE ?? "/api";

export class ApiError extends Error {
  constructor(message: string, readonly status: number, readonly quality?: InputQuality) { super(message); this.name = "ApiError"; }
}

/** Turns any backend error body into an ApiError. A 422 carries an input_quality object, not a string. */
export function toApiError(status: number, body: unknown): ApiError {
  const detail = (body as { detail?: unknown } | null)?.detail;
  if (typeof detail === "string") return new ApiError(detail, status);
  if (detail && typeof detail === "object" && "verdict" in detail) {
    const q = detail as InputQuality;
    return new ApiError(q.verdict, status, q);
  }
  if (Array.isArray(detail)) return new ApiError(detail.map((d: { msg?: string }) => d.msg ?? "Invalid request").join("; "), status);
  if ([502, 503, 504].includes(status) || (status === 500 && body === null)) return new ApiError("The engine is offline. Start uvicorn on port 8000 and try again.", status);
  return new ApiError(`The engine returned an error (HTTP ${status}).`, status);
}

async function request(path: string, init?: RequestInit): Promise<Response> {
  let res: Response;
  try { res = await fetch(`${API_BASE}${path}`, init); }
  catch { throw new ApiError("The engine is offline. Start uvicorn on port 8000 and try again.", 0); }
  if (!res.ok) throw toApiError(res.status, await res.json().catch(() => null));
  return res;
}

export const getJson = async <T,>(path: string): Promise<T> => (await request(path)).json() as Promise<T>;
export const getText = async (path: string): Promise<string> => (await request(path)).text();

export async function postFile<T>(path: string, file: File, fields: Record<string, string> = {}): Promise<T> {
  const form = new FormData();
  form.append("file", file);
  Object.entries(fields).forEach(([k, v]) => form.append(k, v));
  return (await request(path, { method: "POST", body: form })).json() as Promise<T>;
}
