import { AlertTriangle, Check, X } from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { isRejected } from "../../api/guards";
import type { AnalyzeResponse, InputQuality } from "../../api/types";
import { Disclosure, Empty, Notice } from "../../components/ui";
import { useSession } from "../session";

const TITLE = { ok: "File accepted", degraded: "Partial result only", rejected: "File rejected" } as const;
export function Verdict({ q, open }: { q: InputQuality; open?: boolean }) {
  const list = (
    <ul className="space-y-2.5">
      {q.checks.map((c) => {
        const [Icon, color, word] = c.status === "pass" ? [Check, "text-good", "Passed"] : c.status === "warn" ? [AlertTriangle, "text-warn", "Warning"] : [X, "text-bad", "Failed"];
        return <li key={c.check} className="flex gap-3"><Icon size={17} className={`mt-1 shrink-0 ${color}`} aria-label={word} /><span><span className="font-medium">{c.label}.</span> <span className="break-words text-soft">{c.detail}</span></span></li>;
      })}
    </ul>
  );
  return (
    <Notice tone={q.status === "ok" ? "good" : q.status === "degraded" ? "warn" : "bad"} title={TITLE[q.status]}>
      <p className="break-words">{q.verdict}</p>
      {q.checks.length > 0 && <div className="mt-3">{open || q.status !== "ok" ? list : <Disclosure label={`${q.checks.length} input checks`}>{list}</Disclosure>}</div>}
    </Notice>
  );
}

/** Every result page goes through here: no analysis, a rejected file, or the page itself. */
export function ResultGate({ children }: { children: (d: AnalyzeResponse) => ReactNode }) {
  const d = useSession((s) => s.analysis?.response);
  if (!d) return <Empty title="No analysis yet" action={<Link to="/doctor/upload" className="btn-primary">Analyse a file</Link>}>Upload a tumour mutation file, or open one of the bundled cases.</Empty>;
  if (isRejected(d)) return d.input_quality ? <Verdict q={d.input_quality} /> : <Notice tone="bad" title="File rejected">{d.headline_findings[0]?.detail}</Notice>;
  return <>{children(d)}</>;
}
export const NotReportableBanner = ({ d }: { d: AnalyzeResponse }) => {
  const f = d.headline_findings.find((x) => x.kind === "not_reportable");
  return f ? <div className="mb-8"><Notice tone="bad" title={f.headline}>{f.detail}{f.evidence && <p className="mt-1 text-[13px]">{f.evidence}</p>}</Notice></div> : null;
};
export const GateMissing = () => <span className="text-[14px] font-normal leading-snug tracking-normal text-soft">Not available. Run <code className="font-mono text-[13px]">python run_eval.py</code> and restart the engine.</span>;
