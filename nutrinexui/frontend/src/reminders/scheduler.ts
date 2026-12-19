import type { DoseEvent, Medication } from "../care/types";

export const MISSED_AFTER_MS = 2 * 3600_000;
export const SNOOZE_MS = 15 * 60_000;

export type DoseState = "upcoming" | "due" | "snoozed" | "taken" | "taken_late" | "skipped" | "missed";
export interface Dose { med: Medication; at: Date; scheduledFor: string }
export interface TrackedDose extends Dose { state: DoseState; remindAt: Date; note?: string }

export const dateKey = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
export const startOfDay = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate());
export const addDays = (d: Date, n: number) => new Date(d.getFullYear(), d.getMonth(), d.getDate() + n);

/** Every dose expected in [from, to]. Items awaiting review never produce doses. */
export function dosesBetween(meds: Medication[], from: Date, to: Date): Dose[] {
  const out: Dose[] = [];
  for (const med of meds) {
    if (med.status === "pending_doctor_review") continue;
    if (med.status === "stopped" && !med.activeFrom) continue; // declined, never active
    for (let day = startOfDay(from); day <= to; day = addDays(day, 1)) {
      const key = dateKey(day);
      if (!med.daysOfWeek.includes(day.getDay()) || key < med.startDate || (med.endDate && key > med.endDate)) continue;
      for (const t of med.times) {
        const [h, m] = t.split(":").map(Number);
        const at = new Date(day.getFullYear(), day.getMonth(), day.getDate(), h, m);
        const scheduledFor = at.toISOString();
        if (at < from || at > to) continue;
        if (med.activeFrom && scheduledFor < med.activeFrom) continue;
        if (med.stoppedAt && scheduledFor >= med.stoppedAt) continue;
        out.push({ med, at, scheduledFor });
      }
    }
  }
  return out.sort((a, b) => +a.at - +b.at || a.med.name.localeCompare(b.med.name));
}

const keyOf = (medicationId: string, scheduledFor: string) => `${medicationId}|${scheduledFor}`;
export const doseKey = (d: Dose) => keyOf(d.med.id, d.scheduledFor);

/** Attach what happened to each dose. A dose is missed when nothing is logged two hours after it was due (or last snoozed). */
export function trackDoses(doses: Dose[], events: DoseEvent[], now: Date): TrackedDose[] {
  const byDose = new Map<string, DoseEvent[]>();
  for (const e of events) { const k = keyOf(e.medicationId, e.scheduledFor); byDose.set(k, [...(byDose.get(k) ?? []), e]); }
  return doses.map((d) => {
    const ev = (byDose.get(doseKey(d)) ?? []).sort((a, b) => a.at.localeCompare(b.at));
    const snoozes = ev.filter((e) => e.action === "snoozed");
    const final = ev.filter((e) => e.action !== "snoozed").at(-1);
    const lastSnooze = snoozes.at(-1);
    const remindAt = lastSnooze ? new Date(+new Date(lastSnooze.at) + SNOOZE_MS) : d.at;
    let state: DoseState;
    if (final?.action === "taken") state = snoozes.length ? "taken_late" : "taken";
    else if (final) state = "skipped";
    else if (+now < +d.at) state = "upcoming";
    else if (+now - +remindAt > MISSED_AFTER_MS) state = "missed";
    else state = +now >= +remindAt ? "due" : "snoozed";
    return { ...d, state, remindAt, note: final?.note };
  });
}

export const track = (meds: Medication[], events: DoseEvent[], from: Date, to: Date, now: Date) => trackDoses(dosesBetween(meds, from, to), events, now);

/** The dose to put in front of the patient: anything due now, else the next one within a week. */
export function nextDose(meds: Medication[], events: DoseEvent[], now: Date): TrackedDose | null {
  const all = track(meds, events, new Date(+now - 24 * 3600_000), addDays(now, 7), now);
  return all.filter((d) => ["due", "snoozed", "upcoming"].includes(d.state)).sort((a, b) => +a.remindAt - +b.remindAt)[0] ?? null;
}

const SETTLED: DoseState[] = ["taken", "taken_late", "skipped", "missed"];
export interface Adherence { taken: number; skipped: number; missed: number; total: number; rate: number | null }
export function summarise(doses: TrackedDose[]): Adherence {
  const s = doses.filter((d) => SETTLED.includes(d.state));
  const taken = s.filter((d) => d.state.startsWith("taken")).length;
  const skipped = s.filter((d) => d.state === "skipped").length;
  return { taken, skipped, missed: s.length - taken - skipped, total: s.length, rate: s.length ? taken / s.length : null };
}
export const lastDays = (meds: Medication[], events: DoseEvent[], days: number, now: Date) => track(meds, events, addDays(now, 1 - days), now, now);

export function topSkipReason(doses: TrackedDose[]): string | null {
  const n = new Map<string, number>();
  doses.forEach((d) => { if (d.state === "skipped" && d.note) n.set(d.note, (n.get(d.note) ?? 0) + 1); });
  return [...n].sort((a, b) => b[1] - a[1])[0]?.[0] ?? null;
}
