import type { AnalyzeResponse } from "./types";

/** The input cannot carry any result at all: every result panel must go. */
export const isRejected = (d: AnalyzeResponse) => d.input_quality?.status === "rejected" || d.headline_findings[0]?.kind === "input_rejected";
/** Nothing in the read-out may be acted on. */
export const isNotReportable = (d: AnalyzeResponse) => isRejected(d) || d.headline_findings.some((f) => f.kind === "not_reportable");
export const therapyWithheld = (d: AnalyzeResponse) => isRejected(d) || (d.oncology_board.withheld === true && d.oncology_board.withheld_scope !== "signature_derived");
/** Signature weights are diagnostics rather than findings. */
export const signaturesAdvisory = (d: AnalyzeResponse) =>
  isNotReportable(d) || d.signatures.reportable === false || d.headline_findings.some((f) => f.kind === "signatures_not_reportable");
/** The patient sees one gentle card and nothing else. */
export const hideFromPatient = (d: AnalyzeResponse) => isNotReportable(d) || therapyWithheld(d);
