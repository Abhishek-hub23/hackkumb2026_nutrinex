import { describe, expect, it } from "vitest";
import type { DoseEvent, Medication } from "../care/types";
import { dosesBetween, lastDays, nextDose, summarise, topSkipReason, track } from "./scheduler";

const at = (h: number, m = 0, day = 10) => new Date(2026, 5, day, h, m); // 10 June 2026, a Wednesday
const med = (x: Partial<Medication> = {}): Medication => ({ id: "m", name: "M", kind: "medicine", dose: "1", times: ["08:00", "20:00"], daysOfWeek: [0, 1, 2, 3, 4, 5, 6], startDate: "2026-06-01", addedBy: "doctor", status: "active", ...x });
const ev = (action: DoseEvent["action"], due: Date, when: Date, note?: string): DoseEvent => ({ id: `${+when}`, medicationId: "m", scheduledFor: due.toISOString(), action, at: when.toISOString(), note });
const state = (events: DoseEvent[], now: Date) => track([med()], events, at(0), at(12), now)[0].state;

describe("scheduler", () => {
  it("finds the next dose, across midnight", () => {
    expect(nextDose([med()], [], at(6))?.at).toEqual(at(8));
    expect(nextDose([med()], [ev("taken", at(20), at(20, 5)), ev("taken", at(8), at(8, 5))], at(21))?.at).toEqual(at(8, 0, 11));
  });
  it("respects weekdays, start and end", () => {
    expect(dosesBetween([med({ daysOfWeek: [4] })], at(0), at(23))).toHaveLength(0);
    expect(dosesBetween([med({ startDate: "2026-06-11" })], at(0), at(23))).toHaveLength(0);
    expect(dosesBetween([med({ endDate: "2026-06-09" })], at(0), at(23))).toHaveLength(0);
  });
  it("marks a dose missed after two hours, not before", () => {
    expect(state([], at(7, 59))).toBe("upcoming");
    expect(state([], at(8))).toBe("due");
    expect(state([], at(10))).toBe("due");
    expect(state([], at(10, 1))).toBe("missed");
  });
  it("brings a snoozed dose back after 15 minutes", () => {
    const s = [ev("snoozed", at(8), at(8, 5))];
    expect(state(s, at(8, 10))).toBe("snoozed");
    expect(state(s, at(8, 20))).toBe("due");
    expect(state([...s, ev("taken", at(8), at(8, 21))], at(9))).toBe("taken_late");
  });
  it("never reminds about items waiting for review, or declined", () => {
    expect(nextDose([med({ status: "pending_doctor_review" })], [], at(6))).toBeNull();
    expect(nextDose([med({ status: "stopped", stoppedAt: at(9).toISOString() })], [], at(6))).toBeNull();
  });
  it("does not count doses from before an item was added or after it stopped", () => {
    expect(dosesBetween([med({ activeFrom: at(12).toISOString() })], at(0), at(23)).map((d) => d.at)).toEqual([at(20)]);
    expect(dosesBetween([med({ status: "stopped", activeFrom: at(0).toISOString(), stoppedAt: at(12).toISOString() })], at(0), at(23)).map((d) => d.at)).toEqual([at(8)]);
  });
  it("summarises adherence and the common skip reason", () => {
    const events = [ev("taken", at(8, 0, 9), at(8, 1, 9)), ev("skipped", at(20, 0, 9), at(20, 1, 9), "Forgot")];
    const d = lastDays([med()], events, 2, at(12));
    expect(summarise(d)).toEqual({ taken: 1, skipped: 1, missed: 1, total: 3, rate: 1 / 3 });
    expect(topSkipReason(d)).toBe("Forgot");
    expect(summarise([]).rate).toBeNull();
  });
});
