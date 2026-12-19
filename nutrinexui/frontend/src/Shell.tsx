import { Bell, CircleUser, Home, Salad, Sparkles } from "lucide-react";
import { Link, NavLink, Outlet, useLocation, useNavigate, useOutletContext } from "react-router-dom";
import { useHealth } from "./api/hooks";
import { useDiet, useMedications } from "./care/hooks";
import { cx, Segmented } from "./components/ui";
import { useSession } from "./doctor/session";
import { en } from "./i18n/en";
import type { TrackedDose } from "./reminders/scheduler";

export type Role = "patient" | "doctor";
const KEY = "nutrinex-role";
export const lastRole = (): Role => (localStorage.getItem(KEY) === "patient" ? "patient" : "doctor");
export const rememberRole = (r: Role) => localStorage.setItem(KEY, r);

function EngineStatus() {
  const { data, isPending } = useHealth();
  const ok = data?.status === "ok";
  if (isPending) return <span className="text-[13px] text-soft">Connecting</span>;
  return (
    <span className="flex items-center gap-2 text-[13px] text-soft" role="status" title={ok ? `Engine online, version ${data.version}` : "Engine offline, start uvicorn on port 8000"}>
      <span aria-hidden className={cx("h-2 w-2 rounded-full", ok ? "bg-good" : "bg-bad")} />
      <span className="hidden md:inline">{ok ? `Engine online, v${data.version}` : "Engine offline, start uvicorn on port 8000"}</span>
      <span className="sr-only md:hidden">{ok ? "Engine online" : "Engine offline"}</span>
    </span>
  );
}

export function Header({ role }: { role: Role }) {
  const go = useNavigate();
  return (
    <header className="sticky top-0 z-30 border-b border-line bg-white/90 backdrop-blur">
      <div className="mx-auto grid h-16 max-w-[1240px] grid-cols-[1fr_auto_1fr] items-center gap-3 px-4 sm:px-6">
        <Link to={role === "patient" ? "/patient/home" : "/doctor/overview"} className="flex items-center gap-2 justify-self-start text-[18px] font-semibold tracking-tight"><img src="/icon.svg" alt="" className="h-7 w-7" /><span className="hidden sm:inline">NutriNex</span></Link>
        <Segmented label="View" value={role} onChange={(r) => go(r === "patient" ? "/patient/home" : "/doctor/overview")} options={[{ value: "patient", label: "Patient" }, { value: "doctor", label: "Doctor" }]} />
        <div className="justify-self-end"><EngineStatus /></div>
      </div>
    </header>
  );
}

const PARAMS = [["signatures", "Signature Accuracy & Network Predictive Lift"], ["clonal", "Clonal Evolution & Resistance Modelling"], ["evidence", "Grounded Clinical / Pathway Explainability"], ["pipeline", "Bioinformatics Pipeline & Reproducibility"]] as const;

export function DoctorLayout() {
  const waiting = useDiet().filter((d) => d.status === "pending").length + useMedications().filter((m) => m.status === "pending_doctor_review").length;
  const item = ({ isActive }: { isActive: boolean }) => cx("flex shrink-0 items-start gap-3 rounded-xl px-3 py-2.5 text-[15px] leading-snug transition-colors", isActive ? "bg-accent/10 font-medium text-accent" : "text-ink/80 hover:bg-canvas");
  return (
    <div className="mx-auto grid w-full max-w-[1400px] flex-1 grid-cols-1 gap-8 px-4 py-6 sm:px-6 lg:grid-cols-[250px_minmax(0,1100px)] lg:py-10">
      <nav aria-label="Doctor" className="-mx-4 flex gap-1 overflow-x-auto px-4 lg:sticky lg:top-24 lg:mx-0 lg:block lg:self-start lg:px-0 lg:space-y-1">
        <NavLink to="/doctor/upload" className={item}>Analyse a file</NavLink>
        <NavLink to="/doctor/overview" className={item}>Overview</NavLink>
        <div aria-hidden className="hidden h-px bg-line lg:my-3 lg:block" />
        {PARAMS.map(([p, label], i) => <NavLink key={p} to={`/doctor/${p}`} className={item}><span className="num shrink-0 font-semibold">{i + 1}</span><span className="max-w-[230px] whitespace-nowrap lg:whitespace-normal"><span className="lg:hidden">{label.split(" ").slice(0, 2).join(" ").replace(/ [&/]$/, "")}</span><span className="hidden lg:inline">{label}</span></span></NavLink>)}
        <div aria-hidden className="hidden h-px bg-line lg:my-3 lg:block" />
        <NavLink to="/doctor/care" className={item}><span className="whitespace-nowrap">Patient Care</span>{waiting > 0 && <span className="num ml-auto rounded-full bg-accent px-2 text-[13px] font-medium leading-5 text-white" aria-label={`${waiting} waiting for review`}>{waiting}</span>}</NavLink>
      </nav>
      <main id="main" className="min-w-0"><Outlet /></main>
    </div>
  );
}

export function PatientLayout() {
  const due = useOutletContext<TrackedDose[]>();
  const tabs = [["home", en.nav.home, Home], ["results", en.nav.results, Sparkles], ["food", en.nav.food, Salad], ["reminders", en.nav.reminders, Bell], ["profile", en.nav.profile, CircleUser]] as const;
  return (
    <div className="flex-1 text-[17px]">
      <nav aria-label="Patient" className="fixed inset-x-0 bottom-0 z-30 border-t border-line bg-white/95 pb-[env(safe-area-inset-bottom)] backdrop-blur sm:static sm:border-b sm:border-t-0">
        <div className="mx-auto flex max-w-[720px] justify-around sm:justify-center sm:gap-2 sm:py-2">
          {tabs.map(([to, label, Icon]) => (
            <NavLink key={to} to={`/patient/${to}`} className={({ isActive }) => cx("relative flex min-h-[56px] flex-1 flex-col items-center justify-center gap-0.5 rounded-xl text-[12px] font-medium sm:min-h-[42px] sm:flex-none sm:flex-row sm:gap-2 sm:px-4 sm:text-[15px]", isActive ? "text-accent sm:bg-accent/10" : "text-soft")}>
              <span className="relative"><Icon size={20} aria-hidden />{to === "reminders" && due.length > 0 && <span className="num absolute -right-2.5 -top-1.5 rounded-full bg-accent px-1.5 text-[11px] leading-4 text-white" aria-label={`${due.length} due now`}>{due.length}</span>}</span>{label}
            </NavLink>
          ))}
        </div>
      </nav>
      <main id="main" className="mx-auto w-full max-w-[720px] px-4 py-8 sm:py-12"><Outlet context={due} /></main>
    </div>
  );
}

export function Footer({ role }: { role: Role }) {
  const { pathname } = useLocation();
  const disclaimer = useSession((s) => s.analysis?.response.oncology_board.disclaimer);
  return (
    <footer className={cx("mt-10 border-t border-line", role === "patient" && "mb-16 sm:mb-0")}>
      <div className={cx("mx-auto space-y-2 px-4 py-6 text-[13px] leading-relaxed text-soft sm:px-6", role === "patient" ? "max-w-[720px]" : "max-w-[1400px]")}>
        {role === "patient" ? <p>{en.footer}</p> : disclaimer && pathname !== "/doctor/upload" && <p>{disclaimer}</p>}
        <p>Demo mode: both views share one browser.</p>
      </div>
    </footer>
  );
}
