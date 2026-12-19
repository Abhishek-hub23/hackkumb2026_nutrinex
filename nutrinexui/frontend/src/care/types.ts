import type { AnalyzeResponse } from "../api/types";

export type DietPref = "vegetarian" | "eggetarian" | "non_vegetarian" | "vegan" | "jain";
export type Symptom = "nausea" | "low_appetite" | "mouth_sores" | "diarrhoea" | "constipation" | "taste_changes" | "fatigue";
export type Cuisine = "north_indian" | "south_indian" | "west_indian" | "east_indian" | "other";

export interface PatientProfile {
  id: string; displayName: string; dietPreference: DietPref; allergies: string[]; dislikes: string[]; cuisine: Cuisine;
  currentSymptoms: Symptom[]; treatmentPhase: "before_treatment" | "during_treatment" | "after_treatment"; language: "en" | "hi";
}
export interface Medication {
  id: string; name: string; kind: "medicine" | "supplement"; dose: string; instructions?: string;
  times: string[]; daysOfWeek: number[]; startDate: string; endDate?: string;
  addedBy: "doctor" | "patient"; status: "active" | "pending_doctor_review" | "stopped";
  /** Doses are only expected between these two moments. */
  activeFrom?: string; stoppedAt?: string; doctorNote?: string;
}
export interface DoseEvent { id: string; medicationId: string; scheduledFor: string; action: "taken" | "skipped" | "snoozed"; at: string; note?: string }
export interface DietSuggestion {
  id: string; foodId: string; reasonTags: string[]; cautions: string[];
  status: "pending" | "approved" | "rejected"; doctorNote?: string; decidedAt?: string;
}
export interface DietDecision { status: "approved" | "rejected"; doctorNote?: string }
export interface StoredAnalysis { response: AnalyzeResponse; analysedAtISO: string; filename: string }

export const DEFAULT_PROFILE: PatientProfile = {
  id: "demo-patient", displayName: "", dietPreference: "vegetarian", allergies: [], dislikes: [], cuisine: "north_indian",
  currentSymptoms: [], treatmentPhase: "during_treatment", language: "en",
};
