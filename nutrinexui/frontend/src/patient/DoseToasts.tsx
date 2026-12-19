import { AnimatePresence, motion } from "framer-motion";
import { X } from "lucide-react";
import { useState } from "react";
import { useLocation } from "react-router-dom";
import { doseKey, type TrackedDose } from "../reminders/scheduler";
import { DoseActions, timeOf } from "./DoseActions";

/** In-app reminder, so nothing depends on notification permission. Home and Reminders already show the dose itself. */
export function DoseToasts({ due }: { due: TrackedDose[] }) {
  const [hidden, setHidden] = useState<string[]>([]), { pathname } = useLocation();
  const id = (d: TrackedDose) => `${doseKey(d)}|${+d.remindAt}`;
  const d = /home|reminders/.test(pathname) ? undefined : due.find((x) => !hidden.includes(id(x)));
  return (
    <div aria-live="polite" className="fixed inset-x-4 bottom-20 z-40 mx-auto max-w-md sm:bottom-6">
      <AnimatePresence>{d && (
        <motion.div key={id(d)} initial={{ y: 24, opacity: 0 }} animate={{ y: 0, opacity: 1 }} exit={{ y: 24, opacity: 0 }} className="rounded-card border border-line bg-white p-5 shadow-xl">
          <div className="mb-3 flex items-start justify-between gap-3"><p><b>{d.med.name}</b><span className="block text-[15px] text-soft">{d.med.dose}, due at {timeOf(d.at)}</span></p><button type="button" aria-label="Hide this reminder" className="grid h-9 w-9 place-items-center rounded-full hover:bg-canvas" onClick={() => setHidden([...hidden, id(d)])}><X size={17} /></button></div>
          <DoseActions dose={d} />
        </motion.div>)}</AnimatePresence>
    </div>
  );
}
