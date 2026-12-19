import { Plus } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { care } from "../../care";
import { uid } from "../../care/actions";
import { useDoses, useMedications } from "../../care/hooks";
import { DoseCalendar } from "../../components/charts/care";
import { DeviceNote, Drawer, Empty, Field, PageTitle } from "../../components/ui";
import { en } from "../../i18n/en";
import { addDays, dateKey, doseKey, lastDays, startOfDay, track } from "../../reminders/scheduler";
import { useNow } from "../../reminders/useReminders";
import { DoseRow } from "../DoseRow";

const t = en.reminders;
function AddSupplement({ onDone }: { onDone: () => void }) {
  const [name, setName] = useState(""), [dose, setDose] = useState(""), [time, setTime] = useState("09:00");
  const save = async (e: FormEvent) => {
    e.preventDefault(); if (!name.trim() || !dose.trim() || !time) return;
    await care.upsertMedication({ id: uid(), name: name.trim(), dose: dose.trim(), kind: "supplement", times: [time], daysOfWeek: [0, 1, 2, 3, 4, 5, 6], startDate: dateKey(new Date()), addedBy: "patient", status: "pending_doctor_review" });
    onDone();
  };
  return <form onSubmit={(e) => void save(e)} className="space-y-5"><p className="rounded-xl bg-warnbg px-4 py-3">{t.pendingNote}</p><Field label="What is it called?"><input className="field" required value={name} onChange={(e) => setName(e.target.value)} /></Field><Field label="How much do you take?"><input className="field" required placeholder="1 capsule" value={dose} onChange={(e) => setDose(e.target.value)} /></Field><Field label="What time?"><input type="time" required className="field" value={time} onChange={(e) => setTime(e.target.value)} /></Field><button type="submit" className="btn-primary">Send to my doctor</button></form>;
}

export default function Reminders() {
  const meds = useMedications(), events = useDoses(), now = useNow(), [adding, setAdding] = useState(false);
  const active = meds.filter((m) => m.status === "active"), pending = meds.filter((m) => m.status === "pending_doctor_review"), declined = meds.filter((m) => m.status === "stopped" && !m.activeFrom);
  const today = track(meds, events, startOfDay(now), new Date(+addDays(now, 1) - 1), now), month = lastDays(meds, events, 30, now);
  const granted = typeof Notification !== "undefined" && Notification.permission === "granted";
  return (
    <>
      <PageTitle title={t.title} sub={granted ? t.works : <>{t.noPush} <Link to="/patient/profile" className="font-medium text-accent underline underline-offset-2">{en.profile.turnOn}</Link></>} />
      {active.length === 0 && pending.length === 0 ? <Empty title={en.home.noSchedule}>{en.home.noScheduleBody}</Empty> : <>
        <h2 className="text-[22px] font-semibold">{t.today}</h2>
        {today.length ? <ul className="divide-y divide-line">{today.map((d) => <DoseRow key={doseKey(d)} dose={d} actions />)}</ul> : <p className="mt-2 text-soft">{t.noDoses}</p>}
        {month.length > 0 && <section className="mt-10"><h2 className="mb-3 text-[22px] font-semibold">{t.history}</h2><DoseCalendar doses={month} now={now} /></section>}
        <h2 className="mt-10 text-[22px] font-semibold">{t.list}</h2>
        <ul className="divide-y divide-line">
          {active.map((m) => <li key={m.id} className="py-4"><p className="font-medium">{m.name}</p><p className="num text-[15px] text-soft">{[m.dose, m.times.join(" and "), m.instructions?.toLowerCase()].filter(Boolean).join(", ")}</p></li>)}
          {pending.map((m) => <li key={m.id} className="py-4 text-soft"><p className="font-medium">{m.name} <span className="font-normal">({t.pending.toLowerCase()})</span></p><p className="text-[15px]">{t.pendingNote}</p></li>)}
        </ul></>}
      {declined.map((m) => <div key={m.id} className="mt-3 rounded-xl bg-warnbg px-4 py-3"><p className="font-medium">{t.declined}: {m.name}</p>{m.doctorNote && <p>{m.doctorNote}</p>}</div>)}
      <button type="button" className="btn-quiet mt-6" onClick={() => setAdding(true)}><Plus size={17} aria-hidden />{t.add}</button>
      <Drawer open={adding} onClose={() => setAdding(false)} title={t.add}><AddSupplement onDone={() => setAdding(false)} /></Drawer>
      <DeviceNote />
    </>
  );
}
