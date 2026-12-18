import { BadgeCheck } from "lucide-react";
import { Link } from "react-router-dom";
import type { DietSuggestion } from "../../care/types";
import { DeviceNote, Empty, PageTitle } from "../../components/ui";
import type { Food } from "../../diet/catalog";
import { SECTIONS } from "../../diet/engine";
import { en } from "../../i18n/en";
import { FoodArt } from "../FoodArt";
import { useApprovedFoods } from "../useFoods";

const t = en.food;
const day = (iso?: string) => (iso ? new Date(iso).toLocaleDateString("en-IN", { day: "numeric", month: "long" }) : "");

export function FoodCard({ food: f, suggestion: s }: { food: Food; suggestion: DietSuggestion }) {
  return (
    <article className="flex gap-5 py-6">
      <FoodArt kind={f.art} color={f.color} size={76} />
      <div className="min-w-0"><h3 className="text-[19px] font-semibold leading-snug">{f.name}{f.nameHi && <span lang="hi" className="ml-2 font-normal text-soft">{f.nameHi}</span>}</h3>
        <p className="mt-1">{f.why}</p><p className="mt-1 text-soft">Try: {f.servingIdea.charAt(0).toLowerCase() + f.servingIdea.slice(1)}.</p>
        {s.doctorNote && <p className="mt-3 rounded-xl bg-accent/[0.08] px-4 py-3 text-[16px]"><span className="block text-[14px] font-semibold text-accent">{t.note}</span>{s.doctorNote}</p>}
        <p className="mt-3 flex items-center gap-1.5 text-[14px] font-medium text-accent"><BadgeCheck size={17} aria-hidden />{t.approved(day(s.decidedAt))}</p></div>
    </article>
  );
}

export default function FoodPage() {
  const { foods, waiting } = useApprovedFoods();
  const section = (f: Food) => SECTIONS.find((s) => f.tags.includes(s)) ?? "gentle";
  return (
    <>
      <PageTitle title={t.title} sub={t.sub} />
      {foods.length === 0 && (waiting ? <Empty title={t.pending}>{t.pendingBody}</Empty> : <Empty title={t.none} action={<Link className="btn-primary" to="/patient/profile">{t.toProfile}</Link>}>{t.noneBody}</Empty>)}
      {SECTIONS.map((s) => { const mine = foods.filter((x) => section(x.food) === s); return mine.length > 0 && <section key={s} className="mb-8"><h2 className="text-[22px] font-semibold">{t.sections[s as keyof typeof t.sections]}</h2><div className="divide-y divide-line">{mine.map((x) => <FoodCard key={x.food.id} {...x} />)}</div></section>; })}
      {foods.length > 0 && <p className="text-soft">{t.askFirst}{waiting && ` ${t.pending}`}</p>}
      <DeviceNote />
    </>
  );
}
