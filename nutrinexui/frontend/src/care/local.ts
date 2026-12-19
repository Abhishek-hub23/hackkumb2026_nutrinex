import type { CareRepository } from "./repository";
import { useCareStore, type CareState } from "./store";
import type { DietDecision, DietSuggestion, DoseEvent, Medication, PatientProfile, StoredAnalysis } from "./types";

/** Care data in this browser. A BroadcastChannel keeps other tabs in step. */
export class LocalCareRepository implements CareRepository {
  private listeners = new Set<() => void>();
  private channel = typeof BroadcastChannel === "undefined" ? null : new BroadcastChannel("nutrinex-care");

  constructor() {
    if (this.channel) this.channel.onmessage = async () => { await useCareStore.persist.rehydrate(); this.emit(); };
  }
  private emit() { this.listeners.forEach((f) => f()); }
  private async write(fn: (s: CareState) => Partial<CareState>) {
    useCareStore.setState(fn);
    this.channel?.postMessage("changed");
    this.emit();
  }
  subscribe(fn: () => void) { this.listeners.add(fn); return () => { this.listeners.delete(fn); }; }

  async getPatient() { return useCareStore.getState().patient; }
  async savePatient(patient: PatientProfile) { await this.write(() => ({ patient })); }
  async getLatestAnalysis() { return useCareStore.getState().analysis; }
  async saveAnalysis(analysis: StoredAnalysis) { await this.write(() => ({ analysis })); }
  async listMedications() { return useCareStore.getState().medications; }
  async upsertMedication(m: Medication) {
    await this.write((s) => ({ medications: s.medications.some((x) => x.id === m.id) ? s.medications.map((x) => (x.id === m.id ? m : x)) : [...s.medications, m] }));
  }
  async deleteMedication(id: string) {
    await this.write((s) => ({ medications: s.medications.filter((m) => m.id !== id), doses: s.doses.filter((d) => d.medicationId !== id) }));
  }
  async logDose(e: DoseEvent) { await this.write((s) => ({ doses: [...s.doses, e] })); }
  async listDoseEvents(from: string, to: string) { return useCareStore.getState().doses.filter((d) => d.scheduledFor >= from && d.scheduledFor <= to); }
  async listDietSuggestions() { return useCareStore.getState().diet; }
  async replaceDietSuggestions(diet: DietSuggestion[]) { await this.write(() => ({ diet })); }
  async decideDiet(id: string, d: DietDecision) {
    await this.write((s) => ({ diet: s.diet.map((x) => (x.id === id ? { ...x, ...d, decidedAt: new Date().toISOString() } : x)) }));
  }
}
