import { Check, Clock } from "lucide-react";
import { useState } from "react";
import { logDose } from "../care/actions";
import { cx } from "../components/ui";
import { en } from "../i18n/en";
import type { TrackedDose } from "../reminders/scheduler";

export const timeOf = (d: Date) => d.toLocaleTimeString("en-IN", { hour: "numeric", minute: "2-digit" });

export function DoseActions({ dose, big }: { dose: TrackedDose; big?: boolean }) {
  const [asking, setAsking] = useState(false);
  const log = (a: "taken" | "skipped" | "snoozed", note?: string) => void logDose(dose.med.id, dose.scheduledFor, a, note);
  if (asking) return (
    <div role="group" aria-label={en.reminders.why}><p className="mb-2 text-[15px] text-soft">{en.reminders.why}</p>
      <div className="flex flex-wrap gap-2">{en.skipReasons.map((r) => <button key={r} type="button" className="btn-quiet" onClick={() => log("skipped", r)}>{r}</button>)}<button type="button" className="btn-quiet" onClick={() => log("skipped")}>Skip without a reason</button><button type="button" className="btn text-soft" onClick={() => setAsking(false)}>Back</button></div></div>
  );
  return (
    <div className="flex flex-wrap gap-2">
      <button type="button" aria-label={`${en.actions.taken}: ${dose.med.name}`} className={cx("btn-primary", big && "min-h-[50px] flex-1 text-[17px]")} onClick={() => log("taken")}><Check size={18} aria-hidden />{en.actions.taken}</button>
      {dose.state !== "upcoming" && <button type="button" aria-label={`${en.actions.snooze}: ${dose.med.name}`} className={cx("btn-quiet", big && "min-h-[50px]")} onClick={() => log("snoozed")}><Clock size={16} aria-hidden />{en.actions.snooze}</button>}
      <button type="button" aria-label={`${en.actions.skip}: ${dose.med.name}`} className={cx("btn-quiet", big && "min-h-[50px]")} onClick={() => setAsking(true)}>{en.actions.skip}</button>
    </div>
  );
}
