import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import raw from "./__fixtures__/stage_analyze_response.json";
import { toApiError } from "./api/client";
import type { AnalyzeResponse } from "./api/types";
import { CHANNELS, profileValues } from "./components/charts/Sbs96Plot";
import Clonal from "./doctor/pages/Clonal";
import Evidence, { Board } from "./doctor/pages/Evidence";
import Overview from "./doctor/pages/Overview";
import Signatures from "./doctor/pages/Signatures";
import { differingKeys, stableStringify, useSession } from "./doctor/session";
import { ResultCards } from "./patient/pages/Results";
import { explainSignature } from "./patient/signatureExplainers";

const base = raw as unknown as AnalyzeResponse;
const make = (fn: (d: AnalyzeResponse) => void) => { const d = structuredClone(base); fn(d); return d; };
const show = (node: ReactNode) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter>{node}</MemoryRouter></QueryClientProvider>);
const doctor = (node: ReactNode, d: AnalyzeResponse) => { useSession.setState({ analysis: { response: d, analysedAtISO: "2026-01-01", filename: "x.maf" } }); return show(node); };
const body = () => document.body.textContent ?? "";
const withhold = (d: AnalyzeResponse) => { d.headline_findings = [{ kind: "not_reportable", headline: "Not reportable" }, ...d.headline_findings.map((f) => ({ ...f, advisory_only: true }))]; Object.assign(d.oncology_board, { withheld: true, withheld_scope: "all", withheld_reason: "Two tumours in one file", withheld_therapy_count: 4 }); };

class NoObserver { observe() {} unobserve() {} disconnect() {} }
beforeEach(() => { vi.stubGlobal("IntersectionObserver", NoObserver); vi.stubGlobal("fetch", vi.fn(async () => new Response("{}", { status: 503 }))); });
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe("96 channels", () => {
  it("uses the canonical COSMIC order and fills gaps with zero", () => {
    expect(CHANNELS).toHaveLength(96);
    expect([CHANNELS[0], CHANNELS[15], CHANNELS[16], CHANNELS[95]]).toEqual(["A[C>A]A", "T[C>A]T", "A[C>G]A", "T[T>G]T"]);
    expect(new Set(CHANNELS).size).toBe(96);
    const v = profileValues({ "A[C>A]C": 7 });
    expect([v[0], v[1], v.reduce((a, b) => a + b)]).toEqual([0, 7, 7]);
  });
});

describe("doctor guards", () => {
  it("renders every result page from a real response", () => {
    for (const P of [Overview, Signatures, Clonal, Evidence]) { doctor(<P />, base); expect(screen.getAllByRole("heading", { level: 1 })).toHaveLength(1); cleanup(); }
  });
  it("handles a missing clone reconstruction", () => {
    const d = make((x) => { x.clonal_evolution = null; x.warnings = ["No usable VAF, clonal reconstruction skipped"]; });
    doctor(<Clonal />, d);
    expect(screen.getByText("No clone reconstruction")).toBeTruthy();
    expect(body()).toContain("clonal reconstruction skipped");
    cleanup(); doctor(<Overview />, d); expect(screen.queryByText("Clones, now and projected")).toBeNull();
  });
  it("leads with the not-reportable banner and marks the rest advisory", () => {
    doctor(<Overview />, make(withhold));
    expect(screen.getByRole("alert").textContent).toContain("Not reportable");
    expect(screen.getAllByText("Advisory, not actionable").length).toBeGreaterThan(1);
    expect(body()).not.toContain("undefined");
  });
  it("shows no therapy when everything is withheld", () => {
    show(<Board d={make(withhold)} />);
    expect(body()).toContain("4 therapy matches withheld"); expect(body()).toContain("Two tumours in one file"); expect(body()).not.toContain("Olaparib");
  });
  it("keeps variant-level therapy when only signature claims are withheld", () => {
    show(<Board d={make((d) => Object.assign(d.oncology_board, { withheld: true, withheld_scope: "signature_derived", withheld_reason: "Few mutations" }))} />);
    expect(body()).toContain("Olaparib");
  });
  it("prints each citation and evidence id on the card", () => {
    show(<Board d={base} />);
    for (const b of base.oncology_board.supported_therapies[0].biomarkers) { expect(body()).toContain(b.citation.reference); expect(body()).toContain(b.evidence_id); }
  });
  it("renders the no-evidence notice as a result", () => {
    show(<Board d={make((d) => { d.oncology_board.supported_therapies = []; d.oncology_board.no_evidence_notice = "No therapy evidence matched."; })} />);
    expect(screen.getByText("No therapy evidence matched.")).toBeTruthy();
  });
  it("hides every result for a rejected file", () => {
    doctor(<Signatures />, make((d) => { d.input_quality = { ...d.input_quality!, status: "rejected", verdict: "Wrong genome" }; }));
    expect(body()).toContain("Wrong genome"); expect(body()).not.toContain("SBS18"); expect(body()).not.toContain("This patient's match"); expect(screen.queryByRole("img")).toBeNull();
  });
  it("labels the six-channel fallback", () => {
    doctor(<Signatures />, make((d) => { d.signatures.resolution = "SBS6"; d.signatures.profile_96 = { "C>A": 4, "C>T": 9 }; }));
    expect(body()).toContain("Reduced resolution (6 channels)");
  });
});

describe("patient guards", () => {
  it("never shows drugs, resistance or statistics", () => {
    show(<ResultCards d={base} />);
    expect(body()).toContain("A DNA repair tool isn't working well");
    expect(body()).not.toMatch(/olaparib|resistan|lethal|aggressive|p-value|z-score|burden/i);
  });
  it("shows one gentle card and nothing else when results are withheld", () => {
    show(<ResultCards d={make(withhold)} />);
    expect(body()).toContain("needs a closer look"); expect(screen.queryAllByRole("article")).toHaveLength(0);
  });
  it("does not explain unreliable signatures as findings", () => {
    show(<ResultCards d={make((d) => { d.signatures.reportable = false; })} />);
    expect(body()).toContain("did not have enough information"); expect(body()).not.toContain("DNA repair tool");
  });
  it("skips the family tree without clones, and treats no research match as normal", () => {
    show(<ResultCards d={make((d) => { d.clonal_evolution = null; d.oncology_board.supported_therapies = []; })} />);
    expect(body()).not.toContain("family tree"); expect(body()).toContain("That is a normal result");
  });
  it("matches explainers in the agreed order", () => {
    const e = (signature: string, x = {}) => explainSignature({ signature, dna_repair_defect: null, treatment_exposure: null, proposed_etiology: null, ...x }).animation;
    expect([e("SBS6", { dna_repair_defect: "mismatch repair deficiency" }), e("SBS31", { treatment_exposure: "platinum" }), e("SBS7a"), e("SBS13"), e("SBS99")]).toEqual(["spellcheck", "stamp", "sun", "scissors", "helix"]);
  });
});

describe("api and reproducibility", () => {
  it("reads both error shapes", () => {
    expect(toApiError(400, { detail: "Uploaded file is empty." }).message).toBe("Uploaded file is empty.");
    const q = toApiError(422, { detail: { status: "rejected", verdict: "Unreadable", checks: [] } });
    expect([q.message, q.quality?.status]).toEqual(["Unreadable", "rejected"]);
  });
  it("ignores key order and timings when comparing runs", () => {
    expect(stableStringify({ b: 1, a: [2, { d: 1, c: null }] })).toBe(stableStringify({ a: [2, { c: null, d: 1 }], b: 1 }));
    expect(differingKeys({ timings_ms: 1, seed: 1, x: 2 }, { timings_ms: 2, seed: 1, x: 3 })).toEqual(["x"]);
  });
});
