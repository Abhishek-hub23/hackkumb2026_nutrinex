# Frontend contract

Everything the React/Next app needs comes from **one** call.

```
POST  {API_BASE}/analyze        multipart/form-data
```

`API_BASE` is the Render URL. Set `NUTRINEX_ALLOWED_ORIGINS` on the backend to
the Vercel origin before going live; it defaults to `*` for development.

A working reference implementation of every chart below already exists in
[`app/static/dashboard.html`](../app/static/dashboard.html) — plain JS and
inline SVG, no libraries. Read it when a field is unclear; it is kept in step
with the API by a test that runs its render code against a real response.

---

## Calling it

```ts
const form = new FormData();
form.append("file", file);                  // the only required field

const res  = await fetch(`${API_BASE}/analyze`, { method: "POST", body: form });
const data = await res.json();
if (!res.ok) throw new Error(data.detail);  // see "Errors" below
```

Optional form fields, all with sensible defaults — you normally send none of them:

| Field | Default | Why you might change it |
|---|---|---|
| `seed` | `42` | Reproducibility. Echoed back in `response.seed`. |
| `purity` | *estimated* | Override tumour purity if the lab supplied it. |
| `bootstrap` | `20` | `0` drops signature stability and saves ~150 ms. |
| `pathway_permutations` | `200` | Lower for speed; raises the p-value floor. |
| `include_raw_profile` | `true` | `false` omits `signatures.profile_96` (~4 KB). |

**Timing.** About **1 second** for a 2,400-variant MAF; roughly 3 s at 10,000
variants. Show a spinner, don't bother with progress events. Response is
~20 KB of JSON.

---

## What comes back

Top-level keys: `nutrinex_version`, `seed`, `input_quality`, `input`,
`headline_findings`, `signatures`, `clonal_evolution`, `pathways`,
`oncology_board`, `therapy_rotation`, `warnings`, `timings_ms`,
`reproducibility`.

### `input_quality` — render this before anything else

This decides whether the rest of the response may be shown as a result at
all. Render it above the fold, every time, including when it says `ok`.

```jsonc
{
  "status": "rejected",              // "ok" | "degraded" | "rejected"
  "verdict": "This file is not usable input: The reference allele matched the
              genome at only 0% of 42 checked positions ...",
  "signatures_reportable": false,    // mirrors signatures.reportable
  "n_failed": 1,
  "n_warnings": 2,
  "blocking_reasons": ["..."],       // one string per failed check
  "checks": [
    { "check":  "genomic_coordinates",
      "label":  "Positions match a human reference build",
      "status": "fail",              // "pass" | "warn" | "fail"
      "detail": "The reference allele matched the genome at only 0% of 42 ...",
      "value":  0.0 }
  ],
  "thresholds": { "min_reference_agreement": 0.8, ... }
}
```

**What each status obliges the UI to do**

| `status` | UI |
|---|---|
| `ok` | Green banner. Show everything normally. |
| `degraded` | Amber banner carrying `verdict`. Show the result, but check `signatures.reportable` before presenting any signature weight as a finding. |
| `rejected` | Red banner carrying `verdict`, and **hide or grey out every result panel**. Do not display `reconstruction_cosine_similarity`, the signature chart, the clone tree or any therapy. |

`checks[]` is designed to be rendered as a list with a tick, an exclamation
mark or a cross per row — that is what the bundled dashboard does, and it is
what makes the verdict auditable rather than a black box.

### `signatures.reportable`

A boolean on the signatures block itself, so a component that only receives
that block still knows. When `false`, `signatures.not_reportable_reason`
says why, and every number in the block is a diagnostic rather than a
finding. Label it as such in the UI — the bundled dashboard renames the KPI
to "Reconstruction cosine (diagnostic only)".

### `headline_findings[]` — render these first

The three or four things a clinician reads before anything else. Already
ordered by importance.

```jsonc
{ "kind": "dna_repair_deficiency",
  "headline": "Homologous recombination deficiency detected: SBS3 carries 16% of the mutation burden.",
  "detail":   "SBS3 proposed aetiology: Defective homologous recombination ...",
  "evidence": "COSMIC Mutational Signatures v3.4" }
```

`kind` is one of `not_reportable`, `dna_repair_deficiency`,
`prior_treatment_exposure`, `low_ccf_resistant_branch`, `pathway_disruption`,
`grounded_therapy`, `no_grounded_therapy`. Colour-code on `kind`; never parse
`headline`.

**`not_reportable` is special and must be handled.** When it appears it is always
first, and it means the input cannot carry a per-patient clinical read-out at all:
the file held more than one tumour sample, or fewer than 30 classified mutations, or
the profile reconstructs below cosine 0.80. Render it as a prominent warning banner,
not as another finding card. It carries no `evidence` field, so guard against
rendering `undefined`.

Every other finding in the same response then carries `"advisory_only": true`. Render
those dimmed and clearly not actionable. The signature, clone and pathway panels still
hold real numbers and should still be shown — they are useful for inspection — but
nothing in that response is a recommendation.

### `signatures`

```jsonc
{
  "resolution": "SBS96",                    // or "SBS6" — see Degradation
  "reference_catalogue": "COSMIC_v3.4_SBS_GRCh37",
  "reconstruction_cosine_similarity": 0.9916,
  "sbs": [
    { "signature": "SBS3",
      "weight": 0.158,                      // fraction of burden, sums to ~1
      "mutations_attributed": 379.2,
      "proposed_etiology": "Defective homologous recombination DNA damage repair",
      "dna_repair_defect": "homologous recombination deficiency",  // or null
      "treatment_exposure": null,                                  // or "platinum"
      "bootstrap_stability": 1.0,                                  // or null
      "reference": "COSMIC Mutational Signatures v3.4" }
  ],
  "indel": { "signatures": [...] } | null,
  "profile_96": { "A[C>A]A": 31, ... }      // only non-zero channels;
}                                           // when resolution is "SBS6" the keys
                                            // are the 6 classes: "C>A", ...
```

- **Signature table:** `weight` as a bar. Badge any row where
  `dna_repair_defect` or `treatment_exposure` is non-null — those are the
  clinically interesting ones.
- **96-bar plot:** `profile_96` is keyed by channel, **non-zero channels only**,
  so generate the canonical order yourself and default missing keys to 0:

  ```ts
  const SUBS  = ["C>A","C>G","C>T","T>A","T>C","T>G"];
  const BASES = ["A","C","G","T"];
  const channels = SUBS.flatMap(s => BASES.flatMap(a => BASES.map(b => `${a}[${s}]${b}`)));
  const values   = channels.map(c => profile_96[c] ?? 0);
  ```

  Colour in blocks of 16 — that is the convention every COSMIC figure uses.
  **When `resolution === "SBS6"`** the same field holds 6 substitution-class
  counts instead; draw a 6-bar chart, not an empty 96-channel one.
- `bootstrap_stability` is how often the signature survived resampling. Below
  ~0.6, show it as uncertain. `null` means the check was skipped (too few
  mutations, or `bootstrap=0`).

### `clonal_evolution` — **may be `null`**

`null` when the file carries no usable VAF. Check before rendering; `warnings`
will say why.

```jsonc
{
  "purity": 0.86,
  "purity_source": "estimated from VAF distribution (clonal peak 0.429)",
  "n_clones": 3,
  "clones": [
    { "clone_id": 0, "role": "trunk",   // "trunk" | "branch" | "subclone"
      "label": "Trunk (founding clone, CCF 0.90)",
      "parent": null,                   // clone_id, or null for the root
      "ccf": 0.898, "ccf_sd": 0.071,
      "n_mutations": 1489,
      "genes": ["ATM", "BARD1", ...],   // capped at 40
      "driver_genes": ["BRCA1"],        // genes with an evidence row
      "signature_weights": { "SBS3": 0.16, ... } }  // may be {}
  ],
  "tree_edges": [ { "parent": null, "child": 0 }, { "parent": 0, "child": 1 } ],
  "fishplot": {
    "timepoints": ["diagnosis", "under_therapy_projected"],
    "series": [ { "clone_id": 0, "label": "...", "role": "trunk",
                  "parent": null, "n_mutations": 1489,
                  "driver_genes": ["BRCA1"],
                  "fractions": [0.898, 0.1616] } ]
  },
  "vaf_histogram": { "n_bins": 20, "range": [0, 1], "counts": [0, 3, ...] },
  "ccf_histogram": { "n_bins": 20, "range": [0, 1], "counts": [1, 0, ...] }
}
```

- **Tree:** walk `tree_edges` from `parent: null`. Size each node by `ccf`,
  colour by `role`. Green trunk / amber branch reads well.
- **Fishplot:** `fishplot.series[].fractions` is already aligned to
  `fishplot.timepoints` — feed it straight to a stacked-area or line chart.
  **These are cancer cell fractions, not VAFs**, and the second timepoint is a
  *model projection, not an observation*. Label it as such; `fishplot.note`
  carries that wording.
- A clone's `signature_weights` is the interesting bit: a treatment signature
  appearing only in a low-CCF branch is therapy-driven evolution.
- **VAF/CCF histograms:** 20 equal bins over [0, 1], binned server-side.
  These are *observed* distributions — draw them even when only one clone
  resolved. The dashed marker at `purity/2` is the expected clonal
  heterozygous peak.

### `pathways`

```jsonc
{
  "method": "random-walk-with-restart over a curated protein interaction graph ...",
  "n_permutations": 200, "seed": 42,
  "genes_matched_to_graph": 138,
  "genes_not_in_graph": 80,
  "genes_not_in_graph_examples": ["TTN", "MUC16", ...],
  "pathways": [
    { "pathway": "Fanconi Anaemia Pathway",
      "disruption_score": 0.00412, "z_score": 7.02, "p_value": 0.005,
      "genes_in_pathway": 17, "mutated_genes_in_pathway": 17,
      "mutated_genes": [...],
      "implicated_by_propagation": ["ERCC4", ...],  // NOT mutated themselves
      "fraction_directly_hit": 1.0 }
  ],
  "significant_pathways": ["Fanconi Anaemia Pathway", ...]   // p <= 0.05
}
```

Sorted by descending `z_score`, so take the first ~12. Badge rows whose
`pathway` appears in `significant_pathways`.

`implicated_by_propagation` is worth surfacing explicitly — those genes carry
no mutation but sit next to ones that do. It is the clearest demonstration of
reasoning beyond a gene list.

### `oncology_board` — read the policy fields before designing this

```jsonc
{
  "grounding_policy":     "Every therapy named below comes from a row ...",
  "corroboration_policy": "A therapy claim that rests on a DNA-repair pathway ...",
  "evidence_table": { "total_rows": 31, "rows_matched_by_this_tumour": 8,
                      "rows_corroborated": 3, "rows_uncorroborated": 5,
                      "source_databases": ["COSMIC/PubMed", "PubMed/AURA3", ...] },
  "supported_therapies": [
    { "drug": "Olaparib",
      "direction": "sensitivity",
      "best_evidence_level": "A",                 // A..E
      "n_supporting_biomarkers": 3,
      "signature_corroborated": true,
      "clones_involved": [0, 2],
      "biomarkers": [
        { "evidence_id": "NX-EV-001",
          "biomarker": { "gene_or_signature": "BRCA1",
                         "alteration": "loss-of-function",
                         "alteration_type": "loss_of_function" },
          "matched_on": "gene",                   // specific_variant | gene | signature
          "signature_corroboration": "corroborated",
          "signature_corroboration_detail": "The mutational signature profile agrees: SBS3 at 15.8% ...",
          "clone_id": 0,
          "citation": { "source_database": "PubMed/OlympiAD",
                        "reference": "Robson ME et al. OlympiAD extended follow-up ...",
                        "pmid": "36893711", "doi": "10.1016/j.ejca.2023.01.031",
                        "url": "https://pubmed.ncbi.nlm.nih.gov/36893711/" },
          "summary": "Randomised phase III evidence that ..." }
      ] }
  ],
  "therapies_with_resistance_evidence": [ /* same shape */ ],
  "unconfirmed_gene_level_findings":    [ /* flat biomarker objects */ ],
  "prognostic_evidence":                [ /* flat biomarker objects */ ],
  "n_ungrounded_claims": 0,
  "disclaimer": "Research and decision-support output. Not a diagnosis ...",
  "no_evidence_notice": "...",   // present when nothing matched, or when withheld
  "withheld": true,              // present only when the read-out was withheld
  "withheld_reason": "This file contains 515 different tumour samples ...",
  "withheld_therapy_count": 4    // how many therapy entries were removed
}
```

Three things the UI must get right, because they are what the explainability
score is awarded for:

1. **Every citation must be visible on the therapy card**, not behind a hover or
   a modal. Render `citation.reference` as text and link `citation.url`
   (or `https://doi.org/{doi}`). Show `evidence_id` too so a judge can grep
   `data/reference/therapy_evidence.tsv`.
2. **`unconfirmed_gene_level_findings` must be visually separate and clearly
   not a recommendation.** These matched a real cited row on a gene call alone,
   but the signature profile does not support the pathway having failed. Render
   them dimmed, under a heading like "Grounded, but not recommended", with
   `signature_corroboration_detail` as the explanation. Do not merge them into
   `supported_therapies`.
3. **Render `no_evidence_notice` when the therapy lists are empty.** An empty
   state saying "no therapy evidence matched this tumour" is a correct result,
   not a bug — do not hide it or show a generic "nothing found".
4. **Check `withheld_scope` before hiding anything.** `"all"` means a pooled
   or unusable input and nothing clinical may be shown. `"signature_derived"`
   means only the signature-based claims were removed: the therapy panel still
   holds directly observed variant evidence and must still be rendered.
5. **If `withheld_scope` is `"all"`, do not render a therapy panel at all.** The lists are
   empty by design, not because nothing matched. Show `withheld_reason` in its place.
   `withheld_therapy_count` says how many entries were removed, which is worth
   showing: "4 therapy matches withheld" is more honest than silence.
   `therapy_rotation.available` is `false` with the same reason.

Badge `signature_corroborated: true`, and show `direction` as
sensitivity (green) vs resistance (red).

### `therapy_rotation`

```jsonc
{ "available": true,
  "model": { "type": "deterministic logistic clone-competition model",
             "base_growth_rate_per_cycle": 0.22, "seed": 42,
             "caveat": "Parameters are fixed model constants, not fitted to ..." },
  "drugs_considered": ["Olaparib"],
  "drug_grounding": { "Olaparib": ["NX-EV-001", ...] },
  "recommended_rotation": {
    "schedule": ["Olaparib"],
    "cycles_simulated": 24,
    "burden_trajectory": [1.0, 0.63, ...],          // plot this
    "per_clone_trajectory": { "0": [...], "1": [...] },
    "time_to_resistance_cycles": null,              // null = never, within horizon
    "final_tumour_burden": 0.09,
    "peak_resistant_clone_fraction": 0.31 },
  "best_monotherapy": { /* same shape */ } | null,
  "rotation_advantage_cycles": 4 | null,
  "schedules": [ /* top 8, same shape */ ] }
```

When `available` is `false`, show `reason`. **Always render `model.caveat`
next to the chart** — this is a simulation under stated assumptions, not a
prediction, and presenting it as a prediction is the single easiest way to lose
the explainability marks.

### `warnings[]` — show these, don't swallow them

Plain-English strings about anything that degraded: missing trinucleotide
context, no copy number, too few mutations, clonal reconstruction skipped. A
visible amber panel is the right treatment. Judges reward a system that says
what it could not do.

### `timings_ms` and `reproducibility`

`timings_ms` breaks down `ingest_ms`, `signatures_ms`, `clonal_ms`,
`pathways_ms`, `evidence_ms`, `therapy_ms`, `total_ms`. Worth a small footer —
a sub-second end-to-end number is a good look on stage.

---

## Other endpoints you will want

| Endpoint | Use it for |
|---|---|
| `POST /analyze` | one tumour, the full analysis. This is the main call. |
| `POST /analyze/cohort` | a multi-sample file. Returns one compact result per `Tumor_Sample_Barcode`. Fields: `input.n_samples_in_file`, `input.n_samples_analysed`, and `samples[]` with `sample_id`, `n_variants`, `resolution`, `signatures[]`, `n_clones`, `clones`, `significant_pathways`, `supported_therapies`, `withheld`, `headline`, `warnings`. Form fields: `max_samples` (default 50, cap 500), `seed`, `bootstrap`, `pathway_permutations`. |
| `POST /parse` | a file-inspector view with no analysis: `columns_seen`, `n_snvs_with_trinucleotide_context`, `context_source_used`, `resolution_that_would_be_used`, `warnings`. Good for an upload preview, and the first thing to call when a user says their file does not work. |
| `GET /config` | seeds, thresholds, gate limits, which reference builds are bundled. |
| `GET /signatures?q=` | the COSMIC catalogue with aetiologies; use it to render a signature glossary. |
| `GET /pathways` | pathway sets and graph size. |
| `GET /evidence` | the whole therapy evidence table, for an "all evidence" page. |
| `GET /reference/tables` | every bundled table with row counts, for a provenance panel. |
| `GET /cohort` | the benchmark cohort summary and its provenance text. |
| `GET /gates` | the recorded pass/fail results, for a results page that cannot drift from the evaluation. |
| `GET /demo`, `GET /demo/{name}` | the bundled fixtures, so the UI can offer "load a demo case". |

## Degradation you must handle

| Situation | How it shows up | What the UI should do |
|---|---|---|
| No trinucleotide context | `signatures.resolution === "SBS6"` | Label the signature panel as reduced resolution and draw `profile_96` as a **6-bar substitution chart** — the 96-channel layout renders empty. `warnings` explains. |
| No VAF / allele counts | `clonal_evolution === null` | Hide the tree and fishplot panels, show the warning instead of an empty chart. |
| No copy-number column | a `warnings` entry | Note that CCFs assume diploid. |
| Few mutations | a `warnings` entry; `bootstrap_stability` may be `null` | Mark signature weights as uncertain. |
| Nothing actionable | therapy lists empty, `no_evidence_notice` present | Render the notice. This is a correct answer. |
| Too few indels | a `warnings` entry; `signatures.indel === null` | Hide the indel panel. |
| A whole cohort file was uploaded | `headline_findings[0].kind === "not_reportable"`, `oncology_board.withheld === true`, `input.sample_ids.length > 1` | Banner at the top with `withheld_reason`. No therapy panel. Other panels dimmed and labelled advisory. |
| Too few mutations to identify a signature | same `not_reportable` shape | Same banner. The weights are still in the response for inspection. |
| Not GRCh37 | a `warnings` entry; `input` reports the build the file declared | Note the build. With context resolved the signature fit is still valid, only the coordinates differ; without context the warning says the fit is on the 6-channel fallback. |
| No CONTEXT column | usually nothing: the context is read from the bundled reference and `signatures.resolution` stays `"SBS96"`. A `warnings` entry names the build used and how many SNVs were filled. | Show the warning. Do not label the result reduced-resolution; it is not. |
| Context could not be derived | `signatures.resolution === "SBS6"` plus a warning | Label the signature panel reduced resolution, as before. |
| Small file, hotspots present | `oncology_board.withheld === true` with `withheld_scope === "signature_derived"`, `headline_findings[0].kind === "signatures_not_reportable"` | Keep the therapy panel: those claims are variant-level and valid. Mark the signature panel advisory and show the notice. |
| Comma-separated or preamble-laden file | a `warnings` entry, parsed anyway | Show the warning; no other action needed. |

## Errors

| Status | Meaning | `detail` |
|---|---|---|
| `400` | empty upload | "Uploaded file is empty." |
| `413` | over the size limit | states the limit |
| `422` | not readable as a MAF or VCF | **an `input_quality` object**, same shape as above |
| `500` | a real bug | includes the exception type |

`422` is the common one. Its `detail` is not a string but the same
`input_quality` object a successful response carries, with `status:
"rejected"` and the parser's complaint as the one failed check. That is
deliberate: a file that is invalid and a file that is unreadable are the same
event to a user, so render both through the same component.

```js
const body = await res.json();
if (!res.ok) {
  const d = body.detail;
  if (d && typeof d === "object" && d.status) return showVerdict(d);
  throw new Error(typeof d === "string" ? d : `HTTP ${res.status}`);
}
```

## Other endpoints

| Endpoint | Use |
|---|---|
| `GET /health` | Liveness plus a reference-data check. Good for an uptime badge. |
| `GET /reference` | What is bundled, with byte counts, and `network_calls_at_runtime: 0`. Worth showing on an "About the data" page. |
| `GET /evidence?gene=BRCA1&drug=olaparib` | Browse the evidence table — lets a user audit the grounding themselves. |
| `GET /samples` | Six real TCGA tumours bundled with the service, each with its study, barcode, the aetiology it is known for, the signatures expected from it and the paper to cite. Use these for one-click demo buttons that work offline and on genuine data. |
| `GET /samples/{id}?download=true` | The sample MAF itself, ready to feed straight back into `POST /analyze`. |
| `POST /analyze/sample/{id}` | The same analysis plus an `expectation` block saying what the literature predicts and whether the engine recovered it. Good for an "is this thing working?" page. |
| `GET /demo` | The synthetic demo fixture manifest. |
| `GET /demo/{name}` | A fixture file, e.g. `stage_unseen.maf`. Use it for a "try the demo" button that works offline. |
| `GET /docs` | Interactive OpenAPI docs. |

## Suggested layout

```
Header            NutriNex · track · the backend version
Upload            file picker + "try the demo" button
Summary strip     variants · resolution · reconstruction cosine · clones · purity · runtime
Headline findings headline_findings[] as cards, colour by kind      <- lead with this
Warnings          amber panel, only when warnings.length
Signatures        96-bar plot + the signature table
Two columns       clone tree  |  fishplot + rotation (with the caveat)
Pathways          table, significant rows badged
Oncology board    supported therapies with citations visible,
                  then "Grounded, but not recommended", dimmed
Footer            disclaimer verbatim
```

`app/static/dashboard.html` implements exactly this; crib the SVG helpers
(`sbsPlot`, `treeSvg`, `fishSvg`) if useful — they are ~60 lines each and
dependency-free.
