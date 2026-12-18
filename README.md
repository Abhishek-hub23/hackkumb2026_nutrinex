# NutriNex

**Somatic mutational signature, clonal evolution and cancer resistance forecaster.**
HackKumbh 2026, track MED-03.

Upload a tumour's `.maf` or `.vcf`. Get back one JSON object carrying its COSMIC
mutational signatures, its clonal evolution tree, a pathway-level disruption
map, and therapy evidence that is grounded in a cited database row — or an
explicit statement that nothing is grounded.

---

## Run it in two commands

```bash
pip install -r requirements.txt
python run_eval.py
```

That runs every pass/fail gate and prints the headline numbers. It needs no
network access and no API keys.

To analyse one file:

```bash
python run_eval.py --input demo/stage_unseen.maf
```

To open the built-in oncology board:

```bash
uvicorn app.main:app --port 8000     # then open http://localhost:8000
```

To start the API:

```bash
uvicorn app.main:app --reload --port 8000
# then open http://localhost:8000/docs for an interactive upload form
```

Or with `make`: `make install`, `make eval`, `make serve`, `make test`.

---

## Results

| Gate | Target | Result |
|---|---|---|
| Signature recovery cosine similarity | ≥ 0.90 | **0.9902** over 500 synthetic mixed tumours (5 seeds × 100); 99.0% individually ≥ 0.90 |
| Beat the top-10 canonical oncogene baseline | any lift | **0.9310 vs 0.8048** blind-split macro AUROC on **1,600 real TCGA tumours**, **+0.1261**, winning 5/5 seeds |
| Recover a hidden DNA-repair signature + low-VAF branch clone from an unseen `.maf` | both | **9/9 checks**, SBS3 at 15.8% (true 16.0%), branch CCF 0.099 (true 0.110) |
| Hallucinated drug claims | 0 | **0** |

Full numbers, split hygiene, ablation and failure analysis: [`EVAL_REPORT.md`](EVAL_REPORT.md).

### Checked against real tumours, not only against itself

Six genuine TCGA tumours ship with the service, one per documented mutational
aetiology, each labelled in advance with the COSMIC signatures that aetiology
is known to produce. One command scores the engine against them:

```bash
python scripts/check_agent.py
```

| Sample | Aetiology | Expected | Recovered |
|---|---|---|---|
| `melanoma_uv` (TCGA-EE-A20H-06) | Ultraviolet light | SBS7a/7b | SBS7a 41.2%, SBS7b 33.5% |
| `lung_adeno_tobacco` (TCGA-MP-A4SV-01) | Tobacco smoking | SBS4 | SBS4 15.9% |
| `colorectal_mmr` (TCGA-CK-6751-01) | Mismatch-repair deficiency | SBS6/15/26/44 | SBS15 28.2% |
| `endometrial_pole` (TCGA-A5-A0G2-01) | POLE proofreading loss | SBS10a/10b/28 | SBS10b 14.0%, SBS10a 5.9% |
| `ovarian_hrd` (TCGA-24-1422-01) | Homologous-recombination loss | SBS3 | SBS3 14.5% |
| `bladder_apobec` (TCGA-DK-A2I6-01) | APOBEC deaminase | SBS2/13 | SBS2 19.2%, SBS13 9.5% |

The same command also feeds the engine six files that are *not* valid input
and requires each to be rejected outright, and checks every therapy claim
across all of them for a citation. 27 of 27 checks pass.

---

## A file is judged before it is analysed

The first field of every response is `input_quality`, and it is decided
before any number in the response is allowed to count:

| Verdict | Meaning |
|---|---|
| `ok` | The file is what it claims to be. The read-out stands. |
| `degraded` | Real data, something missing. Part of the answer is withheld; what remains is sound. |
| `rejected` | Not usable input. **No** signature, clone or therapy result is reportable. |

Nine checks produce it, each with its own number and threshold, so the verdict
can be argued with rather than taken on faith. The decisive one is
`genomic_coordinates`: the engine looks up the file's own positions in the
bundled reference genome and asks whether the base sitting there is the
reference allele the file reports. Real somatic data agrees at close to 100%.
A file with invented coordinates, the wrong genome build or an off-by-one
does not, and no amount of downstream mathematics fixes that — so such a file
is rejected rather than quietly analysed.

When the verdict is `rejected`, `signatures.reportable` is `false`, every
therapy is withheld, the rejection is the first headline finding, and the
dashboard greys out the result panels behind a red banner. A cosine
similarity is never presented as a finding on a file that failed admission.

A file that cannot be parsed at all returns HTTP 422 whose `detail` is the
same `input_quality` object, so a frontend needs one rendering path rather
than two.

---

## The one endpoint

```
POST /analyze     multipart file upload (.maf / .vcf)  ->  one JSON object
```

The frontend needs nothing else. Full contract for the React team:
[`docs/FRONTEND_API.md`](docs/FRONTEND_API.md).

### The rest of the API

| Endpoint | What it is for |
|---|---|
| `POST /analyze` | one tumour, the full analysis |
| `POST /analyze/cohort` | a multi-sample file: one analysis per `Tumor_Sample_Barcode`, never pooled |
| `POST /parse` | dry run of the reader. **Start here when a file "does not work"** — it reports which columns were recognised, what had to be derived, and every warning, without running an analysis |
| `GET /` | the built-in offline board |
| `GET /health` | liveness and reference-data check |
| `GET /config` | seeds, thresholds, gate limits, bundled reference builds |
| `GET /reference`, `GET /reference/tables` | what is bundled, with row counts |
| `GET /signatures?q=` | the COSMIC catalogue in use, with aetiologies |
| `GET /pathways` | pathway sets and the interaction graph |
| `GET /evidence` | the therapy evidence table |
| `GET /cohort` | the bundled TCGA benchmark cohort and its provenance |
| `GET /gates` | the recorded pass/fail gate results, read from `results/` |
| `GET /samples` | the six bundled real TCGA tumours, with study, barcode, expected aetiology and citation |
| `GET /samples/{id}` | one sample's provenance; `?download=true` returns the MAF itself |
| `POST /analyze/sample/{id}` | analyse a bundled sample and score the answer against its published aetiology |
| `GET /demo`, `GET /demo/{name}` | the bundled synthetic fixtures |
| `GET /docs` | interactive OpenAPI docs |

### Files with no CONTEXT column

Most MAF exports do not carry a trinucleotide-context column, and without one a
96-channel signature fit is impossible — a six-channel fallback produces
confident nonsense. NutriNex bundles the exome reference sequence for **both
GRCh37 and GRCh38**, two bits per base, 13 MB each, and reads the context out
of it. The build is **not** taken from a column: the file's own reference
alleles are checked against each candidate and the one that explains them wins,
so a file with a missing, wrong or unfamiliar build label is handled the same
as a correct one. A variant whose reference allele disagrees with the genome is
left without context rather than given a guessed one.

Positions outside the exome intervals are not covered. Set
`NUTRINEX_GENOME_FASTA` to a full `.fai`-indexed genome FASTA and it takes
priority, covering any position. Nothing is ever fetched at runtime.

### The built-in board

`app/static/dashboard.html` is served at `/`. It is a complete working UI —
96-bar signature plot, clone tree, fishplot, pathway table and cited therapy
cards — in one self-contained file with **no CDN, no build step and no external
font**, because stage day runs offline and a page that fetches a charting
library from the internet shows nothing. The React/Next app on Vercel replaces
it; until then there is something a judge can click. A test runs its rendering
code against a real API response so it cannot silently drift from the contract.

```bash
curl -X POST http://localhost:8000/analyze -F "file=@demo/stage_unseen.maf"
```

The response is shaped like this (abridged):

```jsonc
{
  "input":              { "n_variants": 2400, "detected_format": "MAF", ... },
  "headline_findings":  [ /* the 3-4 things a clinician reads first */ ],
  "signatures": {
    "resolution": "SBS96",
    "reconstruction_cosine_similarity": 0.9916,
    "sbs": [ { "signature": "SBS3", "weight": 0.158,
               "proposed_etiology": "Defective homologous recombination DNA damage repair",
               "dna_repair_defect": "homologous recombination deficiency",
               "bootstrap_stability": 1.0 }, ... ],
    "indel": { ... },
    "profile_96": { "A[C>A]A": 31, ... }        // for the 96-bar plot
  },
  "clonal_evolution": {
    "purity": 0.86,
    "clones":     [ { "clone_id": 0, "role": "trunk", "ccf": 0.898, "parent": null, ... } ],
    "tree_edges": [ { "parent": null, "child": 0 }, { "parent": 0, "child": 1 } ],
    "fishplot":   { "timepoints": [...], "series": [...] }   // plot this directly
  },
  "pathways":          { "pathways": [...], "significant_pathways": [...] },
  "oncology_board":    { "supported_therapies": [...],
                         "unconfirmed_gene_level_findings": [...],
                         "n_ungrounded_claims": 0 },
  "therapy_rotation":  { "recommended_rotation": { "schedule": ["Olaparib"], ... } },
  "warnings":          [ /* everything that degraded, in plain words */ ],
  "timings_ms":        { "total_ms": 998, ... }
}
```

`clonal_evolution.fishplot` is already in the shape a fishplot or Plotly stacked
area chart wants. `signatures.profile_96` is already the 96-bar SBS plot.

---

## How it works

### 1. Ingestion — `app/ingest/parse.py`

Tolerant MAF and VCF readers. Column aliases cover TCGA, cBioPortal and common
caller output; VAF is derived from allele counts when no VAF column exists;
trinucleotide context is taken from `CONTEXT`, `ref_context`, `flanking_bps` or
a VCF `INFO` field. Format is sniffed, not assumed from the extension.

### 2. Signature decomposition — `app/signatures/`

96-trinucleotide SBS and 83-channel indel count vectors, then assignment against
the bundled COSMIC v3.4 catalogue by **sparse non-negative least squares with
greedy forward selection and backward pruning**.

Why not plain NNLS over all 86 signatures: the catalogue is strongly collinear —
SBS3, SBS5 and SBS40 are all broad and flat — so an unconstrained fit smears
weight across correlated signatures. The reconstruction looks near-perfect while
the recovered *weight vector* is wrong, which is exactly what the gate measures.
Plain NNLS reached about 0.88; sparse selection reaches 0.9902.

The 19 signatures the Alexandrov Lab flags as possible sequencing artefacts are
excluded from the candidate set, as `SigProfilerAssignment` does. That exclusion
is applied identically to synthetic benchmarks and to live stage inputs.

Assignment uses **no random state** and is bit-for-bit deterministic. Bootstrap
stability (how often each signature survives multinomial resampling) is seeded.

### 3. Clonal reconstruction — `app/clonal/reconstruct.py`

Purity is estimated from the clonal peak of the diploid VAF distribution. Each
mutation's VAF becomes a cancer cell fraction corrected for local total copy
number and inferred mutation multiplicity:

```
CCF = VAF × (purity × total_CN + 2 × (1 − purity)) / (purity × multiplicity)
```

CCFs are clustered by a seeded 1-D Gaussian mixture with a BIC search, so the
number of clones is inferred rather than assumed. Clusters are ordered into a
trunk/branch tree by the pigeonhole principle on CCF: a clone may only be the
child of one with a strictly larger CCF and enough unallocated fraction left.

Signatures are then fitted **separately within each clone**, which is what
exposes a platinum or temozolomide signature confined to a late branch — direct
evidence that therapy shaped the tumour's evolution.

### 4. Pathway aggregation — `app/pathway/aggregate.py`

A random-walk-with-restart over the bundled interaction graph spreads each
mutated gene's damage weight to its functional neighbours. The stationary
distribution is aggregated per pathway and compared against a
**degree-preserving permutation null**, so a pathway full of hub proteins does
not score highly purely by topology.

This is the part a hotspot panel cannot do: it takes a tumour whose individual
mutations are each unremarkable and shows that together they collapse a pathway,
and it names genes implicated by propagation that carry no mutation themselves.

### 5. Grounded evidence — `app/evidence/lookup.py`

**There is no code path that can name a therapy without a matching row in
`data/reference/therapy_evidence.tsv`.** No language model, no heuristic, no
fallback. Where nothing matches, the board says so.

On top of grounding there is a **corroboration** check. A single
loss-of-function call in a DNA-repair gene is weak evidence: sequencing noise, a
passenger in a hypermutated background, and a real biallelic knockout all look
identical in a MAF. The mutational signature is the functional readout. So a
therapy claim that rests on a pathway being broken is promoted to a *supported
therapy* only when the signature profile agrees the pathway really failed.
Grounded-but-uncorroborated rows are shown with their citation and the reason
they were not promoted, and are never fed to the therapy simulator.

This was not a theoretical concern. The first stage run named pembrolizumab five
times, off random MMR gene mutations in a tumour with no MMR signature at all —
every claim correctly cited and clinically wrong.

### 6. Therapy rotation — `app/clonal/therapy.py`

A deterministic logistic clone-competition model. Per-drug kill rates come
**only** from grounded evidence rows: a drug a row marks as resisted by a gene
in some clone gets the resistant kill floor against that clone. Short rotations
are enumerated and ranked by how long they keep the resistant branch suppressed.
Every response labels this a simulation under a stated model with fixed
constants, not a treatment recommendation.

---

## No hardcoded rules

The submission rules forbid hardcoded demo files, lookup tables and hidden
cheat triggers. Every clinical and biological rule this engine applies is a row
in a TSV under `data/reference/`, carrying its own source and rationale, loaded
by `app/reference_tables.py`:

| File | What it decides |
|---|---|
| `therapy_evidence.tsv` | which therapies may ever be named, each with its citation |
| `signature_corroboration.tsv` | which COSMIC signatures confirm a given gene's pathway actually failed |
| `variant_impact.tsv` | how much functional weight each variant classification carries |
| `excluded_signatures.tsv` | the artefact signatures kept out of the fitting set |
| `baseline_genes_top10.tsv` | the mandatory naive comparison baseline |
| `reactome_pathways.tsv`, `pathway_graph.tsv`, `signature_etiology.tsv` | the pathway sets, interaction graph and aetiologies |

`GET /reference/tables` lists them with row counts and `GET /config` reports
every threshold the engine runs on. There is no code path that treats one input
differently from another, and no fixture is consulted during an analysis.

Synthetic tumours are generated in `app/signatures/synth.py` for one purpose
only: gate 1 is defined by the handbook as recovery of *known* signature
weights, which can only be measured against tumours whose true weights were
planted. They are never used to answer a request.

## What is bundled, and what we could not get

Everything under `data/reference/` is committed. **The service makes zero
network calls at runtime** — `GET /reference` reports this and lists every file.

The COSMIC v3.4 SBS and indel catalogues are the **real published tables**, taken
verbatim from the Alexandrov Lab's own repository.

Three honest gaps, all also recorded in `EVAL_REPORT.md`:

- `civicdb.org` was unreachable, so `therapy_evidence.tsv` is a **verified
  curated subset of 31 rows, not a full CIViC dump**. Every row carries a PMID or
  DOI resolved against PubMed at build time — none written from memory. Drop a
  full CIViC `ClinicalEvidenceSummaries*.tsv` into `data/reference/` and it is
  ingested automatically, no code change.
- `reactome.org` was unreachable, so pathways are named rather than keyed to
  Reactome stable IDs, and the graph is a curated 2,335-edge subset.
- **Gate 2 is measured on 1,600 real TCGA PanCancer Atlas tumours**, bundled in
  `data/cohorts/tcga_pancan.maf.gz` (602,447 mutations across eight cancer types,
  downloaded from the cBioPortal API by `scripts/build_real_cohort.py`, with every
  SNV's trinucleotide context read from the GRCh37 reference and checked against the
  reported reference allele). The simulated cohort is kept and reported alongside it,
  because it is the only one whose true signature weights are known. Run either with
  `python scripts/eval_baseline.py --cohort real|simulated`.

---

## Deploying to Render

`render.yaml` is a complete blueprint. Push the repo, point Render at it, deploy.
Free instance type is enough — CPU only, under 300 MB resident, about 1 second
per analysis.

Set `NUTRINEX_ALLOWED_ORIGINS` to the Vercel frontend's origin once that exists;
it defaults to `*` for development.

---

## Layout

```
app/
  config.py              every seed and threshold, in one place
  main.py                FastAPI: POST /analyze and friends
  pipeline.py            the orchestrator behind /analyze
  ingest/parse.py        MAF and VCF readers
  signatures/            catalogue, 96-channel extraction, sparse NNLS, synthetic generator
  clonal/                CCF, clustering, trunk/branch tree, fishplot, therapy rotation
  pathway/aggregate.py   random-walk propagation and permutation null
  predict/               cohort loader, features, baseline, classifier
  evidence/lookup.py     grounded evidence matching and the oncology board
data/reference/          COSMIC catalogues, pathway graph, evidence tables (all committed)
data/cohorts/            1,600 real TCGA tumours (committed), plus labels and provenance
demo/                    the stage rehearsal fixture and its truth file
scripts/
  harness_signatures.py  gate 1
  eval_baseline.py       gate 2
  make_stage_maf.py      builds the unseen-.maf fixture
  score_stage.py         gate 3 and 4, grades the real pipeline blind
  ablation.py            which feature block drives the lift
  build_reference_tables.py
app/static/            the self-contained built-in board
docs/FRONTEND_API.md   the contract for the React team
tests/                 59 tests
run_eval.py              the one reproducibility command
EVAL_REPORT.md
```

---

## Seeds

`SEED = 42`, 5-run protocol `SEEDS = (42, 43, 44, 45, 46)`, both in
`app/config.py`. Every stochastic step reads its seed from there and the API
echoes it back in the response. Signature assignment is deterministic with no
random state at all.

---

_Research and decision-support output only. Not a diagnosis, and not a treatment
recommendation. Every evidence row must be read against the patient's own
disease context, which may differ from the disease the cited study enrolled._
