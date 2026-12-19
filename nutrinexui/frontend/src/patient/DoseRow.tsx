import { DOSE_STYLE } from "../components/charts/care";
import type { TrackedDose } from "../reminders/scheduler";
import { DoseActions, timeOf } from "./DoseActions";

export function DoseRow({ dose, actions }: { dose: TrackedDose; actions?: boolean }) {
  const s = DOSE_STYLE[dose.state], open = dose.state === "due" || dose.state === "snoozed";
  return (
    <li className="py-4">
      <div className="flex items-center gap-4"><span aria-hidden className="h-3.5 w-3.5 shrink-0 rounded-full border-2" style={{ borderColor: s.color, background: s.hollow ? "transparent" : s.color }} />
        <div className="min-w-0 flex-1"><p className="font-medium">{dose.med.name}</p><p className="text-[15px] text-soft">{[dose.med.dose, dose.med.instructions].filter(Boolean).join(", ")}</p></div>
        <div className="shrink-0 text-right text-[15px]"><p className="num">{timeOf(dose.at)}</p><p className="text-soft">{dose.state === "snoozed" ? `Again at ${timeOf(dose.remindAt)}` : s.label}</p></div></div>
      {actions && open && <div className="mt-3 pl-[30px]"><DoseActions dose={dose} /></div>}
    </li>
  );
}
