import type { DietDecision, DietSuggestion, DoseEvent, Medication, PatientProfile, StoredAnalysis } from "./types";

/** Every read and write of care data goes through here, so the store can move to the backend in one line (care/index.ts). */
export interface CareRepository {
  getPatient(): Promise<PatientProfile>; savePatient(p: PatientProfile): Promise<void>;
  /** The analysis the doctor has chosen to share with the patient. */
  getLatestAnalysis(): Promise<StoredAnalysis | null>; saveAnalysis(a: StoredAnalysis): Promise<void>;
  listMedications(): Promise<Medication[]>; upsertMedication(m: Medication): Promise<void>; deleteMedication(id: string): Promise<void>;
  logDose(e: DoseEvent): Promise<void>; listDoseEvents(fromISO: string, toISO: string): Promise<DoseEvent[]>;
  listDietSuggestions(): Promise<DietSuggestion[]>;
  replaceDietSuggestions(s: DietSuggestion[]): Promise<void>;
  decideDiet(id: string, d: DietDecision): Promise<void>;
  /** Called whenever the data changes, in this tab or another. Returns an unsubscribe function. */
  subscribe(fn: () => void): () => void;
}
