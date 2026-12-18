import { Check, Plus, TriangleAlert, X } from "lucide-react";
import { useState, type FormEvent } from "react";
import { care } from "../../care";
import { approveMedication, clearExample, isExample, loadExample, regenerateDiet, saveMedication, stopMedication, uid } from "../../care/actions";
import { useDiet, useDoses, useMedications, usePatient } from "../../care/hooks";
import type { DietSuggestion, Medication } from "../../care/types";
import { Ring } from "../../components/charts/bars";
import { dailyCounts, DailyDoses, DoseCalendar } from "../../components/charts/care";
import { Chip, cx, DeviceNote, Disclosure, Drawer, Empty, Field, Figure, human, Notice, PageTitle, pct, Toggle } from "../../components/ui";
import { foodById } from "../../diet/catalog";
import { fitsProfile } from "../../diet/engine";
import { FoodArt } from "../../patient/FoodArt";
import { dateKey, lastDays, summarise, topSkipReason } from "../../reminders/scheduler";
import { useNow } from "../../reminders/useReminders";

const DAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
const blank = (): Medication => ({ id: uid(), name: "", kind: "medicine", dose: "", instructions: "", times: ["08:00"], daysOfWeek: [0, 1, 2, 3, 4, 5, 6], startDate: dateKey(new Date()), addedBy: "doctor", status: "active" });
const rate = (r: number | null) => (r === null ? "No data" : pct(r));

function Editor({ med, previous, onClose }: { med: Medication; previous?: Medication; onClose: () => void }) {
  const [m, setM] = useState(med); const set = (p: Partial<Medication>) => setM((x) => ({ ...x, ...p }));
  const valid = m.name.trim() && m.dose.trim() && m.times.length > 0 && m.times.every(Boolean) && m.daysOfWeek.length > 0 && (!m.endDate || m.endDate >= m.startDate);
  const save = async (e: FormEvent) => { e.preventDefault(); if (!valid) return; await saveMedication({ ...m, name: m.name.trim(), dose: m.dose.trim(), endDate: m.endDate || undefined, times: [...new Set(m.times)].sort() }, previous); onClose(); };
  return (
    <form onSubmit={(e) => void save(e)} className="space-y-5">
      <Field label="Name"><input className="field" required value={m.name} onChange={(e) => set({ name: e.target.value })} /></Field>
      <div className="flex gap-2" role="group" aria-label="Type">{(["medicine", "supplement"] as const).map((k) => <Toggle key={k} on={m.kind === k} onClick={() => set({ kind: k })}>{human(k)}</Toggle>)}</div>
      <div className="grid gap-4 sm:grid-cols-2"><Field label="Dose"><input className="field" required placeholder="1 tablet" value={m.dose} onChange={(e) => set({ dose: e.target.value })} /></Field><Field label="Instructions (optional)"><input className="field" placeholder="After food" value={m.instructions ?? ""} onChange={(e) => set({ instructions: e.target.value })} /></Field></div>
      <fieldset><legend className="mb-1.5 text-[14px] font-medium">Times</legend><div className="flex flex-wrap gap-2">{m.times.map((t, i) => <span key={i} className="flex items-center gap-1"><input type="time" aria-label={`Time ${i + 1}`} className="field w-auto" value={t} onChange={(e) => set({ times: m.times.map((x, j) => (j === i ? e.target.value : x)) })} />{m.times.length > 1 && <button type="button" aria-label={`Remove time ${i + 1}`} className="grid h-9 w-9 place-items-center rounded-full hover:bg-canvas" onClick={() => set({ times: m.times.filter((_, j) => j !== i) })}><X size={16} /></button>}</span>)}<button type="button" className="btn-quiet" onClick={() => set({ times: [...m.times, "20:00"] })}><Plus size={16} aria-hidden />Add time</button></div></fieldset>
      <fieldset><legend className="mb-1.5 text-[14px] font-medium">Days</legend><div className="flex flex-wrap gap-2">{DAYS.map((d, i) => <Toggle key={d} on={m.daysOfWeek.includes(i)} onClick={() => set({ daysOfWeek: m.daysOfWeek.includes(i) ? m.daysOfWeek.filter((x) => x !== i) : [...m.daysOfWeek, i].sort() })}>{d}</Toggle>)}</div></fieldset>
      <div className="grid gap-4 sm:grid-cols-2"><Field label="Start"><input type="date" required className="field" value={m.startDate} onChange={(e) => set({ startDate: e.target.value })} /></Field><Field label="End (optional)"><input type="date" min={m.startDate} className="field" value={m.endDate ?? ""} onChange={(e) => set({ endDate: e.target.value })} /></Field></div>
      {previous && <p className="text-[14px] text-soft">Changing times or days starts a new entry, so past doses keep their original times.</p>}
      <button type="submit" className="btn-primary" disabled={!valid}>Save</button>
    </form>
  );
}

function DietCard({ s, onDecide }: { s: DietSuggestion; onDecide: (status: "approved" | "rejected", note: string) => void }) {
  const f = foodById.get(s.foodId), [note, setNote] = useState("");
  if (!f) return null;
  return (
    <li className="card flex flex-col">
      <div className="flex items-start gap-4"><FoodArt kind={f.art} color={f.color} size={56} /><div><h3 className="text-[17px] font-semibold">{f.name}</h3><p className="text-[14px] text-soft">{f.tags.map(human).join(", ")}</p></div></div>
      <p className="mt-3 text-[15px]">{f.why} <span className="text-soft">{f.servingIdea}.</span></p>
      <p className="mt-2 text-[14px] text-soft">Why for this patient: {s.reasonTags.map((r) => r.charAt(0).toLowerCase() + r.slice(1)).join("; ")}.</p>
      {s.cautions.map((c) => <p key={c} className="mt-2 flex gap-2 rounded-xl bg-warnbg px-3 py-2 text-[14px]"><TriangleAlert size={16} className="mt-0.5 shrink-0 text-warn" aria-label="Caution" />{c}</p>)}
      <p className="mt-2 text-[13px] text-soft">{f.source.url ? <a className="underline" href={f.source.url} target="_blank" rel="noopener noreferrer">{f.source.name}</a> : f.source.name}</p>
      <div className="mt-auto pt-4"><input className="field" aria-label={`Note about ${f.name}`} placeholder="Note for the patient (optional)" value={note} onChange={(e) => setNote(e.target.value)} />
        <div className="mt-3 flex gap-2"><button type="button" aria-label={`Approve ${f.name}`} className="btn-primary flex-1" onClick={() => onDecide("approved", note)}><Check size={16} aria-hidden />Approve</button><button type="button" aria-label={`Reject ${f.name}`} className="btn-quiet flex-1" onClick={() => onDecide("rejected", note)}>Reject</button></div></div>
    </li>
  );
}

export default function Care() {
  const meds = useMedications(), events = useDoses(), diet = useDiet(), patient = usePatient(), now = useNow(60_000);
  const [edit, setEdit] = useState<{ med: Medication; previous?: Medication } | null>(null), [declineNote, setDeclineNote] = useState<Record<string, string>>({});
  const review = meds.filter((m) => m.status === "pending_doctor_review"), active = meds.filter((m) => m.status === "active"), stopped = meds.filter((m) => m.status === "stopped");
  const month = lastDays(meds, events, 30, now), week = lastDays(meds, events, 7, now), w = summarise(week), mo = summarise(month);
  const pending = diet.filter((d) => d.status === "pending"), clean = pending.filter((d) => !d.cautions.length), decided = diet.filter((d) => d.status !== "pending").sort((a, b) => (b.decidedAt ?? "").localeCompare(a.decidedAt ?? ""));
  const hasExample = meds.some(isExample);
  return (
    <>
      <PageTitle title="Patient care" sub={patient.displayName ? `Routine and food ideas for ${patient.displayName}.` : "Routine, adherence and food ideas."} action={<button type="button" className="btn-primary" onClick={() => setEdit({ med: blank() })}><Plus size={17} aria-hidden />Add medicine or supplement</button>} />
      {hasExample && <div className="mb-6"><Notice tone="neutral" title="Example data is showing"><p>The items named “Example” and their dose history are made up.</p><button type="button" className="btn-quiet mt-3 bg-white" onClick={() => void clearExample()}>Remove example data</button></Notice></div>}
      {(w.missed >= 3 || review.length > 0) && <div className="mb-6 flex flex-wrap gap-2">{w.missed >= 3 && <Chip tone="warn"><TriangleAlert size={14} aria-hidden />Missed {w.missed} doses this week</Chip>}{review.length > 0 && <Chip tone="warn"><TriangleAlert size={14} aria-hidden />Patient-added supplement awaiting your review</Chip>}</div>}

      <h2 className="mb-4 text-[20px] font-semibold">Adherence</h2>
      {active.length === 0 && mo.total === 0 ? <Empty title="No schedule yet" action={!hasExample && <button type="button" className="btn-quiet bg-white" onClick={() => void loadExample()}>Load example data</button>}>Add a medicine or supplement, and the patient's doses will appear here.</Empty> : (
        <>
          <div className="grid gap-5 lg:grid-cols-[auto_1fr]">
            <section className="card flex items-center gap-8 lg:flex-col lg:justify-center">{[["7 days", w], ["30 days", mo]].map(([l, s]) => { const a = s as typeof w; return <div key={l as string} className="text-center"><Ring value={a.rate} size={112} label={`${l}: ${rate(a.rate)}`}><span className="text-[22px] font-semibold">{a.rate === null ? "–" : pct(a.rate)}</span></Ring><p className="mt-2 text-[14px] text-soft">Last {l as string}</p></div>; })}</section>
            <Figure title="Doses per day" sub="Last 14 days" table={{ head: ["Day", "Taken", "Skipped", "Missed"], rows: dailyCounts(month, now).map((r) => [r.day, r.taken, r.skipped, r.missed]) }}><DailyDoses doses={month} now={now} /></Figure>
          </div>
          <div className="mt-5 space-y-5">{active.map((m) => { const mine = month.filter((d) => d.med.id === m.id), mw = summarise(week.filter((d) => d.med.id === m.id)), reason = topSkipReason(mine); return (
            <Figure key={m.id} title={m.name} sub={`${rate(mw.rate)} over 7 days, ${rate(summarise(mine).rate)} over 30 days${reason ? `. Most common skip reason: ${reason.toLowerCase()}` : ""}`}><DoseCalendar doses={mine} now={now} /></Figure>); })}</div>
        </>
      )}

      <h2 className="mb-4 mt-12 text-[20px] font-semibold">Schedule</h2>
      {review.length > 0 && <ul className="mb-5 space-y-3">{review.map((m) => <li key={m.id} className="rounded-card bg-warnbg p-5"><div className="flex flex-wrap items-center justify-between gap-3"><div><p className="text-[14px] font-medium text-warn">Needs review: added by the patient</p><p className="text-[17px] font-semibold">{m.name}</p><p className="text-[15px] text-soft">{m.dose}, {m.times.join(" and ")}</p></div><div className="flex gap-2"><button type="button" className="btn-primary" onClick={() => void approveMedication(m)}>Approve</button><button type="button" className="btn-quiet bg-white" onClick={() => void stopMedication(m, declineNote[m.id]?.trim() || "Your doctor advises against this one. Please ask them why.")}>Decline</button></div></div><input className="field mt-3" aria-label={`Note if declining ${m.name}`} placeholder="Note shown to the patient if you decline (optional)" value={declineNote[m.id] ?? ""} onChange={(e) => setDeclineNote({ ...declineNote, [m.id]: e.target.value })} /></li>)}</ul>}
      {active.length > 0 ? <ul className="divide-y divide-line border-y border-line">{active.map((m) => <li key={m.id} className="flex flex-wrap items-center justify-between gap-3 py-4"><div><p className="font-semibold">{m.name} <span className="font-normal text-soft">{m.dose}</span></p><p className="num text-[14px] text-soft">{m.times.join(", ")}, {m.daysOfWeek.length === 7 ? "every day" : m.daysOfWeek.map((d) => DAYS[d]).join(" ")}{m.instructions && `, ${m.instructions.toLowerCase()}`}{m.endDate && `, until ${m.endDate}`}</p></div><div className="flex gap-2"><button type="button" className="btn-quiet" onClick={() => setEdit({ med: m, previous: m })}>Edit</button><button type="button" className="btn-quiet" onClick={() => void stopMedication(m)}>Stop</button></div></li>)}</ul> : <p className="text-soft">Nothing is scheduled.</p>}
      {stopped.length > 0 && <div className="mt-4"><Disclosure label={`${stopped.length} stopped`}><ul className="space-y-1 text-[15px] text-soft">{stopped.map((m) => <li key={m.id}>{m.name}, {m.dose}{m.doctorNote && `. ${m.doctorNote}`}</li>)}</ul></Disclosure></div>}

      <div className="mb-4 mt-12 flex flex-wrap items-end justify-between gap-3"><div><h2 className="text-[20px] font-semibold">Food ideas to approve</h2><p className="mt-1 text-soft">The patient sees nothing until you approve it.</p></div>{clean.length > 0 && <button type="button" className="btn-quiet" onClick={() => void (async () => { for (const s of clean) await care.decideDiet(s.id, { status: "approved" }); })()}>Approve all without cautions ({clean.length})</button>}</div>
      <div className="mb-5"><Notice tone="neutral"><b>Patient profile:</b> {human(patient.dietPreference)}, {human(patient.cuisine)} food, {human(patient.treatmentPhase).toLowerCase()}. Allergies: {patient.allergies.join(", ") || "none listed"}. Dislikes: {patient.dislikes.join(", ") || "none listed"}. Symptoms: {patient.currentSymptoms.map((s) => human(s).toLowerCase()).join(", ") || "none listed"}.</Notice></div>
      {pending.length ? <ul className="grid gap-5 sm:grid-cols-2 xl:grid-cols-3">{pending.map((s) => <DietCard key={s.id} s={s} onDecide={(status, note) => void care.decideDiet(s.id, { status, doctorNote: note.trim() || undefined })} />)}</ul> : <Empty title="Nothing waiting" action={<button type="button" className="btn-quiet bg-white" onClick={() => void regenerateDiet()}>Suggest foods from the profile</button>}>Suggestions are built from the patient's diet, culture, allergies, symptoms and treatment phase.</Empty>}
      {decided.length > 0 && <div className="mt-6"><Disclosure label={`${decided.length} decided`}><ul className="divide-y divide-line">{decided.map((s) => { const f = foodById.get(s.foodId); return f && <li key={s.id} className="flex flex-wrap items-center justify-between gap-2 py-2.5 text-[15px]"><span>{f.name}{s.doctorNote && <span className="text-soft">: {s.doctorNote}</span>}</span><span className="flex items-center gap-2">{s.status === "approved" && !fitsProfile(f, patient) && <Chip tone="warn">Hidden: conflicts with profile</Chip>}<span className={cx("text-[14px]", s.status === "approved" ? "text-good" : "text-soft")}>{human(s.status)}</span><button type="button" className="text-[14px] font-medium text-accent hover:underline" onClick={() => void care.decideDiet(s.id, { status: s.status === "approved" ? "rejected" : "approved", doctorNote: s.doctorNote })}>{s.status === "approved" ? "Withdraw" : "Approve"}</button></span></li>; })}</ul></Disclosure></div>}
      <DeviceNote />
      <Drawer open={edit !== null} onClose={() => setEdit(null)} title={edit?.previous ? "Edit schedule" : "Add to schedule"}>{edit && <Editor med={edit.med} previous={edit.previous} onClose={() => setEdit(null)} />}</Drawer>
    </>
  );
}
