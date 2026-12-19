import { Annoyed, Battery, CircleSlash, CookingPot, Droplets, Frown, Hourglass, type LucideIcon } from "lucide-react";
import { useState, type FormEvent } from "react";
import { care } from "../../care";
import { regenerateDiet } from "../../care/actions";
import { usePatientQuery } from "../../care/hooks";
import type { Cuisine, DietPref, PatientProfile, Symptom } from "../../care/types";
import { DeviceNote, Field, human, PageTitle, Toggle } from "../../components/ui";
import { ALLERGENS } from "../../diet/catalog";
import { en } from "../../i18n/en";
import { subscribeToPush } from "../../reminders/push";

const t = en.profile;
const SYMPTOMS: [Symptom, string, LucideIcon][] = [["nausea", "Feeling sick", Annoyed], ["low_appetite", "Not hungry", CookingPot], ["mouth_sores", "Sore mouth", Frown], ["diarrhoea", "Loose stools", Droplets], ["constipation", "Constipation", Hourglass], ["taste_changes", "Food tastes different", CircleSlash], ["fatigue", "Very tired", Battery]];
const DIETS: [DietPref, string][] = [["vegetarian", "Vegetarian"], ["eggetarian", "Eggs, no meat"], ["non_vegetarian", "Non-vegetarian"], ["vegan", "Vegan"], ["jain", "Jain"]];
const CUISINES: [Cuisine, string][] = [["north_indian", "North Indian"], ["south_indian", "South Indian"], ["west_indian", "West Indian"], ["east_indian", "East Indian"], ["other", "Other"]];
const PHASES: [PatientProfile["treatmentPhase"], string][] = [["before_treatment", "Before treatment"], ["during_treatment", "During treatment"], ["after_treatment", "After treatment"]];
const split = (s: string) => s.split(",").map((x) => x.trim()).filter(Boolean);

function Choice<T extends string>({ label, options, value, onPick }: { label: string; options: [T, string][]; value: T; onPick: (v: T) => void }) {
  return <fieldset><legend className="mb-2.5 font-semibold">{label}</legend><div className="flex flex-wrap gap-2">{options.map(([v, l]) => <Toggle key={v} on={v === value} onClick={() => onPick(v)}>{l}</Toggle>)}</div></fieldset>;
}
function Form({ initial }: { initial: PatientProfile }) {
  const [p, setP] = useState(initial), [saved, setSaved] = useState(false);
  const [otherAllergy, setOther] = useState(initial.allergies.filter((a) => !ALLERGENS.includes(a)).join(", ")), [dislikes, setDislikes] = useState(initial.dislikes.join(", "));
  const set = (x: Partial<PatientProfile>) => { setP((c) => ({ ...c, ...x })); setSaved(false); };
  const flip = <T,>(list: T[], v: T) => (list.includes(v) ? list.filter((x) => x !== v) : [...list, v]);
  const save = async (e: FormEvent) => {
    e.preventDefault();
    const next = { ...p, displayName: p.displayName.trim(), allergies: [...p.allergies.filter((a) => ALLERGENS.includes(a)), ...split(otherAllergy)], dislikes: split(dislikes) };
    await care.savePatient(next); await regenerateDiet(next); setSaved(true);
  };
  return (
    <form onSubmit={(e) => void save(e)} className="space-y-9">
      <Field label="What should we call you?"><input className="field" value={p.displayName} onChange={(e) => set({ displayName: e.target.value })} /></Field>
      <Choice label="How do you eat?" options={DIETS} value={p.dietPreference} onPick={(v) => set({ dietPreference: v })} />
      <Choice label="Which food feels like home?" options={CUISINES} value={p.cuisine} onPick={(v) => set({ cuisine: v })} />
      <fieldset><legend className="mb-2.5 font-semibold">Any allergies?</legend><div className="mb-3 flex flex-wrap gap-2">{ALLERGENS.map((a) => <Toggle key={a} on={p.allergies.includes(a)} onClick={() => set({ allergies: flip(p.allergies, a) })}>{human(a)}</Toggle>)}</div><input className="field" aria-label="Other allergies, separated by commas" placeholder="Anything else, separated by commas" value={otherAllergy} onChange={(e) => { setOther(e.target.value); setSaved(false); }} /></fieldset>
      <Field label="Foods you do not like" hint="Separate them with commas."><input className="field" value={dislikes} onChange={(e) => { setDislikes(e.target.value); setSaved(false); }} /></Field>
      <fieldset><legend className="mb-2.5 font-semibold">How do you feel this week?</legend><div className="grid grid-cols-2 gap-3 sm:grid-cols-4">{SYMPTOMS.map(([s, l, Icon]) => { const on = p.currentSymptoms.includes(s); return <button key={s} type="button" aria-pressed={on} onClick={() => set({ currentSymptoms: flip(p.currentSymptoms, s) })} className={`flex min-h-[92px] flex-col items-center justify-center gap-2 rounded-card border p-3 text-center text-[15px] transition-colors ${on ? "border-accent bg-accent/10 font-medium text-accent" : "border-line hover:bg-canvas"}`}><Icon size={24} aria-hidden />{l}</button>; })}</div></fieldset>
      <Choice label="Where are you in treatment?" options={PHASES} value={p.treatmentPhase} onPick={(v) => set({ treatmentPhase: v })} />
      <div className="flex flex-wrap items-center gap-4"><button type="submit" className="btn-primary min-h-[50px] px-7 text-[17px]">Save</button><p role="status" className="text-accent">{saved && t.saved}</p></div>
    </form>
  );
}
function Notifications({ patientId }: { patientId: string }) {
  const [perm, setPerm] = useState(typeof Notification === "undefined" ? "unsupported" : Notification.permission);
  const ask = async () => { const r = await Notification.requestPermission(); setPerm(r); if (r === "granted") await subscribeToPush(patientId).catch(() => false); };
  return <section className="mt-12 border-t border-line pt-8"><h2 className="text-[22px] font-semibold">{t.notify}</h2><p className="mt-1 text-soft">{en.reminders.works}</p><div className="mt-4">{perm === "granted" ? <p className="font-medium text-accent">{t.on}</p> : perm === "denied" ? <p>{t.blocked}</p> : perm === "unsupported" ? <p>{t.unsupported}</p> : <button type="button" className="btn-primary" onClick={() => void ask()}>{t.turnOn}</button>}</div></section>;
}
export default function Profile() {
  const { data: p } = usePatientQuery();
  if (!p) return null;
  return <><PageTitle title={t.title} sub={t.sub} /><Form initial={p} /><Notifications patientId={p.id} /><DeviceNote /></>;
}
