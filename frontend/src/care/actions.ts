import { care } from ".";
import { mergeSuggestions, generateSuggestions } from "../diet/engine";
import { dateKey, dosesBetween } from "../reminders/scheduler";
import type { DoseEvent, Medication, PatientProfile } from "./types";

export const uid = () => crypto.randomUUID();

/** Rebuild the pending food ideas. Foods the doctor already decided on are left alone. */
export async function regenerateDiet(profile?: PatientProfile) {
  const [p, meds, analysis, existing] = await Promise.all([profile ?? care.getPatient(), care.listMedications(), care.getLatestAnalysis(), care.listDietSuggestions()]);
  const drugs = [
    ...meds.filter((m) => m.status !== "stopped").map((m) => m.name),
    ...(analysis?.response.oncology_board.supported_therapies.map((t) => t.drug) ?? []),
  ];
  await care.replaceDietSuggestions(mergeSuggestions(existing, generateSuggestions(p, drugs)));
}

const same = (a: unknown[], b: unknown[]) => JSON.stringify(a) === JSON.stringify(b);

/** Saving a new timetable closes the old entry and opens a new one, so past doses keep the times they were due at. */
export async function saveMedication(next: Medication, previous?: Medication) {
  const now = new Date().toISOString();
  if (previous?.status === "active" && (!same(previous.times, next.times) || !same(previous.daysOfWeek, next.daysOfWeek))) {
    await care.upsertMedication({ ...previous, status: "stopped", stoppedAt: now, doctorNote: "Replaced by a new timetable" });
    await care.upsertMedication({ ...next, id: uid(), activeFrom: now });
  } else {
    await care.upsertMedication({ ...next, activeFrom: next.activeFrom ?? (next.status === "active" ? now : undefined) });
  }
  await regenerateDiet();
}
export async function approveMedication(m: Medication) { await care.upsertMedication({ ...m, status: "active", activeFrom: new Date().toISOString() }); await regenerateDiet(); }
export async function stopMedication(m: Medication, doctorNote?: string) { await care.upsertMedication({ ...m, status: "stopped", stoppedAt: new Date().toISOString(), doctorNote }); await regenerateDiet(); }

export const logDose = (medicationId: string, scheduledFor: string, action: DoseEvent["action"], note?: string) =>
  care.logDose({ id: uid(), medicationId, scheduledFor, action, at: new Date().toISOString(), note });

const EXAMPLE = "example-";
export const isExample = (m: Medication) => m.id.startsWith(EXAMPLE);

/** Clearly labelled example data, so the adherence charts can be shown without waiting a month. */
export async function loadExample() {
  const start = new Date(); start.setDate(start.getDate() - 29); start.setHours(0, 0, 0, 0);
  const base = { daysOfWeek: [0, 1, 2, 3, 4, 5, 6], startDate: dateKey(start), activeFrom: start.toISOString() };
  const meds: Medication[] = [
    { ...base, id: `${EXAMPLE}1`, name: "Example tablet A", kind: "medicine", dose: "1 tablet", instructions: "After food", times: ["08:00", "20:00"], addedBy: "doctor", status: "active" },
    { ...base, id: `${EXAMPLE}2`, name: "Example supplement B", kind: "supplement", dose: "1 capsule", instructions: "With breakfast", times: ["09:00"], addedBy: "doctor", status: "active" },
    { ...base, id: `${EXAMPLE}3`, name: "Example herbal powder", kind: "supplement", dose: "1 teaspoon", times: ["21:00"], addedBy: "patient", status: "pending_doctor_review", activeFrom: undefined },
  ];
  for (const m of meds) await care.upsertMedication(m);
  const now = new Date();
  const reasons = ["Felt sick", "Forgot", "Felt sick", "Ran out"];
  const doses = dosesBetween(meds, start, now).filter((d) => +now - +d.at > 2 * 3600_000);
  for (const [i, d] of doses.entries()) {
    const r = (i * 37 + 11) % 29; // a fixed pattern, not random
    if (r < 2) continue;
    const at = (min: number) => new Date(+d.at + min * 60_000).toISOString();
    const log = (action: DoseEvent["action"], min: number, note?: string) => care.logDose({ id: uid(), medicationId: d.med.id, scheduledFor: d.scheduledFor, action, at: at(min), note });
    if (r < 5) await log("skipped", 10, reasons[i % 4]);
    else { if (r < 8) await log("snoozed", 2); await log("taken", r < 8 ? 18 : 4); }
  }
  await regenerateDiet();
}
export async function clearExample() {
  for (const m of await care.listMedications()) if (isExample(m)) await care.deleteMedication(m.id);
  await regenerateDiet();
}
