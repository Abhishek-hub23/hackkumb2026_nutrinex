"""Execute the built-in dashboard's JavaScript against a real API response.

The board is the fallback if the React frontend is not ready, so "it renders"
needs to be verified rather than assumed. This stubs just enough DOM to call
render() under Node and checks every region actually fills with well-formed
SVG and no NaN, undefined or injected markup.

Skipped when Node is not installed; it is a development check, not a runtime
dependency.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from app.pipeline import AnalysisOptions, analyze

DASHBOARD = REPO / "app" / "static" / "dashboard.html"
STAGE_MAF = REPO / "demo" / "stage_unseen.maf"

HARNESS = r"""
const __els = {};
class El {
  constructor(id){ this.id=id; this._html=""; this._text="";
                   this._classes=new Set();
                   const cl=this._classes;
                   this.classList={add:c=>cl.add(c), remove:c=>cl.delete(c),
                                   toggle:(c,on)=>{on?cl.add(c):cl.delete(c);},
                                   contains:c=>cl.has(c)}; }
  set innerHTML(v){ this._html=String(v); } get innerHTML(){ return this._html; }
  set textContent(v){ this._text=String(v); } get textContent(){ return this._text; }
  set onchange(f){} set onclick(f){}
  set className(v){ this._className=String(v); } get className(){ return this._className||""; }
  querySelectorAll(){ return []; }
  scrollIntoView(){}
  get files(){ return []; }
}
globalThis.document = {
  getElementById: id => (__els[id] ||= new El(id)),
  // render() greys out the result panels when the input verdict rejects the
  // file. There are no panels in this harness, so the sweep is a no-op.
  querySelectorAll: () => [],
};
globalThis.alert = m => { throw new Error("alert(): " + m); };
globalThis.fetch = async () => { throw new Error("network not available"); };
globalThis.FormData = class { append(){} };
globalThis.File = class {};
globalThis.__els = __els;
"""

TAIL = r"""
const data = require(process.argv[2]);
render(data);
const regions = ["verdict","kpi","findings","sigs","clones","paths","therapies",
                 "sbsplot","tree","fish","rotation","policy","disclaimer"];
const problems = [];
for (const id of regions) {
  const el = __els[id];
  const content = (el && (el.innerHTML || el.textContent)) || "";
  if (!content.trim()) problems.push("empty region: #" + id);
}
for (const id of ["sbsplot","tree","fish"]) {
  const h = __els[id].innerHTML;
  const o = (h.match(/<svg/g)||[]).length, c = (h.match(/<\/svg>/g)||[]).length;
  if (o === 0 || o !== c) problems.push("malformed svg in #" + id);
  if (/NaN|undefined|Infinity/.test(h)) problems.push("NaN or undefined in #" + id);
}
const all = Object.values(__els).map(e => e.innerHTML).join("");
if (/<script/i.test(all)) problems.push("script tag injected from data");
console.log(JSON.stringify(problems));
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
@pytest.mark.skipif(not STAGE_MAF.exists(), reason="run `make stage` first")
def test_dashboard_renders_a_real_response(tmp_path):
    result = analyze(STAGE_MAF.read_text(encoding="utf-8"), STAGE_MAF.name,
                     AnalysisOptions(bootstrap=0, pathway_permutations=20))
    payload = tmp_path / "response.json"
    payload.write_text(json.dumps(result), encoding="utf-8")

    html = DASHBOARD.read_text(encoding="utf-8")
    js = re.search(r"<script>(.*?)</script>", html, re.S).group(1)
    script = tmp_path / "check.js"
    script.write_text(HARNESS + js + TAIL, encoding="utf-8")

    proc = subprocess.run(["node", str(script), str(payload)],
                          text=True, capture_output=True, timeout=120)
    assert proc.returncode == 0, f"node failed:\n{proc.stderr}"
    problems = json.loads(proc.stdout.strip().splitlines()[-1])
    assert problems == [], problems


SBS6_TAIL = r"""
const data = require(process.argv[2]);
render(data);
const problems = [];
const plot = __els["sbsplot"].innerHTML;
if (!/<svg/.test(plot)) problems.push("no svg drawn for the SBS6 fallback");
const bars = (plot.match(/<rect/g)||[]).length;
if (bars < 6) problems.push("expected 6 substitution bars, got " + bars);
if (/NaN|undefined|Infinity/.test(plot)) problems.push("NaN or undefined in SBS6 plot");
if (!/Diagnostic only/.test(__els["sigdiag"].textContent))
  problems.push("no diagnostic-only notice on the signature panel");
if (__els["sigtag"].classList.contains("hide"))
  problems.push("diagnostic-only tag stayed hidden");
console.log(JSON.stringify(problems));
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_dashboard_draws_the_sbs6_fallback(tmp_path):
    """A context-less file must draw a 6-bar chart, not an empty 96-channel one.

    Positions 1..14 sit outside every bundled exome interval, so no context
    can be derived and the engine falls back to SBS6 — exactly the input that
    used to render an empty graph.
    """
    header = ("Hugo_Symbol\tChromosome\tStart_Position\tReference_Allele\t"
              "Tumor_Seq_Allele2\tt_ref_count\tt_alt_count\n")
    rows = "".join(f"GENE{i}\t1\t{i}\tC\tT\t60\t40\n" for i in range(1, 15))
    result = analyze(header + rows, "small.maf",
                     AnalysisOptions(bootstrap=0, pathway_permutations=20))
    assert result["signatures"]["resolution"] == "SBS6"
    assert result["signatures"]["reportable"] is False

    payload = tmp_path / "sbs6.json"
    payload.write_text(json.dumps(result), encoding="utf-8")
    html = DASHBOARD.read_text(encoding="utf-8")
    js = re.search(r"<script>(.*?)</script>", html, re.S).group(1)
    script = tmp_path / "check_sbs6.js"
    script.write_text(HARNESS + js + SBS6_TAIL, encoding="utf-8")

    proc = subprocess.run(["node", str(script), str(payload)],
                          text=True, capture_output=True, timeout=120)
    assert proc.returncode == 0, f"node failed:\n{proc.stderr}"
    problems = json.loads(proc.stdout.strip().splitlines()[-1])
    assert problems == [], problems


def test_dashboard_has_no_external_dependencies():
    """Stage day is offline: a board that fetches a library shows nothing."""
    html = DASHBOARD.read_text(encoding="utf-8")
    assert not re.search(r"<script[^>]+src=", html), "external script tag"
    assert not re.search(r"<link[^>]+href=[\"']https?://", html), "external stylesheet"
    assert not re.search(r"@import\s+url\(", html), "css @import"
    # The only outbound links allowed are the citation links the user clicks.
    for url in re.findall(r"href=\"(https?://[^\"]+)", html):
        assert url.startswith(("https://pubmed", "https://doi.org/")), url


WITHHELD_TAIL = r"""
const data = require(process.argv[2]);
render(data);
const problems = [];
const findings = __els["findings"].innerHTML;
if (!/notreportable/.test(findings)) problems.push("no not-reportable banner");
if (/undefined|NaN/.test(findings)) problems.push("undefined or NaN in findings");
const therapies = __els["therapies"].innerHTML;
if (!therapies.trim()) problems.push("empty therapies region");
if (/undefined/.test(therapies)) problems.push("undefined in therapies");
const all = Object.values(__els).map(e => e.innerHTML).join("");
if (/<script/i.test(all)) problems.push("script tag injected from data");
console.log(JSON.stringify(problems));
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_dashboard_shows_the_withheld_banner(tmp_path):
    """A pooled cohort file must render as not reportable, not as a blank page."""
    header = ("Hugo_Symbol\tChromosome\tStart_Position\tReference_Allele\t"
              "Tumor_Seq_Allele2\tt_ref_count\tt_alt_count\tCONTEXT\t"
              "Tumor_Sample_Barcode\n")
    rows = "".join(
        f"BRCA1\t17\t{41245000 + i}\tC\tT\t60\t40\tACG\tSAMPLE_{i % 4}\n"
        for i in range(200))
    result = analyze(header + rows, "cohort.maf",
                     AnalysisOptions(bootstrap=0, pathway_permutations=20))
    assert result["oncology_board"]["withheld"] is True

    payload = tmp_path / "withheld.json"
    payload.write_text(json.dumps(result), encoding="utf-8")
    html = DASHBOARD.read_text(encoding="utf-8")
    js = re.search(r"<script>(.*?)</script>", html, re.S).group(1)
    script = tmp_path / "check_withheld.js"
    script.write_text(HARNESS + js + WITHHELD_TAIL, encoding="utf-8")

    proc = subprocess.run(["node", str(script), str(payload)],
                          text=True, capture_output=True, timeout=120)
    assert proc.returncode == 0, f"node failed:\n{proc.stderr}"
    problems = json.loads(proc.stdout.strip().splitlines()[-1])
    assert problems == [], problems
