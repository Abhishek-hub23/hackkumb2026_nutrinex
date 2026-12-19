import { create } from "zustand";
import { persist } from "zustand/middleware";
import { postFile } from "../api/client";
import { fetchSource, type Source } from "../api/hooks";
import type { AnalyzeResponse, ParseResponse } from "../api/types";
import type { StoredAnalysis } from "../care/types";

interface Session {
  analysis: StoredAnalysis | null; parse: ParseResponse | null; source: Source;
  /** Held in memory only. Demo and sample files are fetched again after a reload. */
  file: File | null;
}
/** What the doctor is looking at now. Kept apart from what has been shared with the patient. */
export const useSession = create<Session>()(
  persist((): Session => ({ analysis: null, parse: null, source: { type: "upload" }, file: null }), {
    name: "nutrinex-doctor-v1", partialize: ({ analysis, parse, source }) => ({ analysis, parse, source }),
  }),
);

export async function runAnalysis(file: File, parse: ParseResponse | null, source: Source) {
  const response = await postFile<AnalyzeResponse>("/analyze", file);
  useSession.setState({ analysis: { response, analysedAtISO: new Date().toISOString(), filename: file.name }, parse, source, file });
}
export async function currentFile(): Promise<File | null> {
  const { file, source } = useSession.getState();
  return file ?? (source.type === "upload" ? null : fetchSource(source));
}

/** JSON with sorted keys, so two responses can be compared byte for byte. */
export function stableStringify(v: unknown): string {
  if (Array.isArray(v)) return `[${v.map(stableStringify).join(",")}]`;
  if (v && typeof v === "object") return `{${Object.entries(v).filter(([, x]) => x !== undefined).sort(([a], [b]) => (a < b ? -1 : 1)).map(([k, x]) => `${JSON.stringify(k)}:${stableStringify(x)}`).join(",")}}`;
  return JSON.stringify(v);
}
export async function sha256(text: string) {
  const d = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
  return [...new Uint8Array(d)].map((b) => b.toString(16).padStart(2, "0")).join("");
}
export function differingKeys(a: object, b: object): string[] {
  const A = a as Record<string, unknown>, B = b as Record<string, unknown>;
  return [...new Set([...Object.keys(A), ...Object.keys(B)])].filter((k) => k !== "timings_ms" && stableStringify(A[k]) !== stableStringify(B[k]));
}
