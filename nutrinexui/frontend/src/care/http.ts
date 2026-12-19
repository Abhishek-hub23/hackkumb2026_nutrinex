import { API_BASE, toApiError } from "../api/client";
import type { CareRepository } from "./repository";
import type { DietDecision, DietSuggestion, DoseEvent, Medication, PatientProfile, StoredAnalysis } from "./types";

/**
 * STUB. None of these endpoints exist in the backend yet (items B2, B3, B4, B6).
 * It is written against the agreed shapes so that switching is one line in care/index.ts.
 */
export class HttpCareRepository implements CareRepository {
  private listeners = new Set<() => void>();
  constructor(private patientId: string) {}

  private async call<T>(method: string, path: string, body?: unknown): Promise<T> {
    const res = await fetch(`${API_BASE}/patients/${this.patientId}${path}`, {
      method, headers: body ? { "Content-Type": "application/json" } : undefined, body: body ? JSON.stringify(body) : undefined,
    });
    if (!res.ok) throw toApiError(res.status, await res.json().catch(() => null));
    if (method !== "GET") this.listeners.forEach((f) => f());
    return (res.status === 204 ? undefined : await res.json()) as T;
  }
  subscribe(fn: () => void) { this.listeners.add(fn); return () => { this.listeners.delete(fn); }; }

  getPatient() { return this.call<PatientProfile>("GET", ""); }
  savePatient(p: PatientProfile) { return this.call<void>("PUT", "", p); }
  getLatestAnalysis() { return this.call<StoredAnalysis | null>("GET", "/analyses/latest"); }
  saveAnalysis(a: StoredAnalysis) { return this.call<void>("POST", "/analyses", a); }
  listMedications() { return this.call<Medication[]>("GET", "/medications"); }
  upsertMedication(m: Medication) { return this.call<void>("PUT", `/medications/${m.id}`, m); }
  deleteMedication(id: string) { return this.call<void>("DELETE", `/medications/${id}`); }
  logDose(e: DoseEvent) { return this.call<void>("POST", "/doses", e); }
  listDoseEvents(from: string, to: string) { return this.call<DoseEvent[]>("GET", `/doses?${new URLSearchParams({ from, to })}`); }
  listDietSuggestions() { return this.call<DietSuggestion[]>("GET", "/diet/suggestions"); }
  /** The server owns the rules once B6 exists, so it regenerates rather than accepting ours. */
  replaceDietSuggestions() { return this.call<void>("POST", "/diet/suggestions/regenerate"); }
  decideDiet(id: string, d: DietDecision) { return this.call<void>("POST", `/diet/suggestions/${id}/decision`, { status: d.status, doctor_note: d.doctorNote }); }
}
