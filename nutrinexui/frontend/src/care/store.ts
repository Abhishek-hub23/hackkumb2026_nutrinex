import { create } from "zustand";
import { persist } from "zustand/middleware";
import { DEFAULT_PROFILE, type DietSuggestion, type DoseEvent, type Medication, type PatientProfile, type StoredAnalysis } from "./types";

export interface CareState {
  patient: PatientProfile; analysis: StoredAnalysis | null; medications: Medication[]; doses: DoseEvent[]; diet: DietSuggestion[];
}
export const useCareStore = create<CareState>()(
  persist((): CareState => ({ patient: DEFAULT_PROFILE, analysis: null, medications: [], doses: [], diet: [] }), { name: "nutrinex-care-v1" }),
);
