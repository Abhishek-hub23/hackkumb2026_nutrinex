import { ChevronRight } from "lucide-react";
import { Link } from "react-router-dom";
import { hideFromPatient } from "../../api/guards";
import { useDoses, useMedications, usePatient, useSharedAnalysis } from "../../care/hooks";
import { Ring } from "../../components/charts/bars";
import { en } from "../../i18n/en";
import { addDays, doseKey, lastDays, nextDose, startOfDay, summarise, track } from "../../reminders/scheduler";
import { useNow } from "../../reminders/useReminders";
import { DoseActions, timeOf } from "../DoseActions";
import { DoseRow } from "../DoseRow";
import { useApprovedFoods } from "../useFoods";
import { FoodCard } from "./Food";
import { cardCount } from "./Results";

const t = en.home;
export default function Home() {
  const patient = usePatient(), meds = useMedications(), events = useDoses(), shared = useSharedAnalysis(), now = useNow(), { foods } = useApprovedFoods();
  const next = nextDose(meds, events, now), start = startOfDay(now);
  const today = track(meds, events, start, new Date(+addDays(now, 1) - 1), now), week = summarise(lastDays(meds, events, 7, now));
  const dayNo = Math.floor((+start - start.getTimezoneOffset() * 60_000) / 86_400_000), food = foods.length ? foods[dayNo % foods.length] : null;
  const isToday = next && startOfDay(next.at) <= start, ready = next && (next.state !== "upcoming" || +next.at - +now < 3600_000);
  return (
    <>
      <h1 className="text-[32px] font-semibold leading-tight">{t.hello(patient.displayName)}</h1>
      <section className="mt-7 rounded-[22px] bg-accent/[0.08] p-6 sm:p-8" aria-label={t.next}>
        {next ? <><p className="text-[15px] font-medium text-accent">{next.state === "due" ? t.dueNow : t.next}</p><h2 className="mt-1 text-[27px] font-semibold leading-tight">{next.med.name}</h2>
          <p className="mt-1">{[next.med.dose, next.med.instructions?.toLowerCase(), `${isToday ? "" : `${next.at.toLocaleDateString("en-IN", { weekday: "long" })} `}${timeOf(next.state === "snoozed" ? next.remindAt : next.at)}`].filter(Boolean).join(", ")}</p>
          {ready && <div className="mt-5"><DoseActions key={doseKey(next)} dose={next} big /></div>}</> : <><h2 className="text-[22px] font-semibold">{meds.some((m) => m.status === "active") ? t.allDone : t.noSchedule}</h2><p className="mt-1">{meds.some((m) => m.status === "active") ? t.allDoneBody : t.noScheduleBody}</p></>}
      </section>
      {today.length > 0 && <section className="mt-10"><h2 className="text-[22px] font-semibold">{t.today}</h2><ul className="divide-y divide-line">{today.map((d) => <DoseRow key={doseKey(d)} dose={d} actions={!next || doseKey(d) !== doseKey(next)} />)}</ul></section>}
      {meds.some((m) => m.status === "active") && <section className="mt-10 flex items-center gap-6"><Ring value={week.rate} size={104} label={week.total ? t.week(week.taken, week.total) : t.weekNone}>{week.rate !== null && <span className="text-[22px] font-semibold">{week.taken}<span className="text-[15px] font-medium text-soft"> of {week.total}</span></span>}</Ring><p className="text-[19px] font-medium leading-snug">{week.total ? t.week(week.taken, week.total) : t.weekNone}</p></section>}
      {food && <section className="mt-10"><h2 className="text-[22px] font-semibold">{t.food}</h2><FoodCard {...food} /></section>}
      <Link to="/patient/results" className="mt-10 flex items-center justify-between gap-4 rounded-card border border-line p-5 transition-colors hover:border-accent"><span><span className="block font-semibold">{t.resultsLink}</span><span className="text-soft">{!shared ? `${en.noResults.title}.` : hideFromPatient(shared.response) ? `${en.closerLook.title}.` : t.results(cardCount(shared.response))}</span></span><ChevronRight className="shrink-0 text-accent" aria-hidden /></Link>
    </>
  );
}
