#!/usr/bin/env python3
"""Adversarial ingestion harness.

Takes one clean MAF and mangles it the way real files arrive: renamed columns,
missing columns, a different genome build, comma separators, a preamble, a
gzipped upload, a whole multi-sample cohort file, a context column that lies.
Every case must either produce an answer with an honest warning, or raise
IngestError with a message a non-programmer can act on. An unhandled exception
is a failure.

    python scripts/fuzz_ingest.py demo/stage_unseen.maf
    python scripts/fuzz_ingest.py --dir /path/with/real/mafs
"""
from __future__ import annotations

import argparse
import gzip
import random
import sys
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.ingest.parse import IngestError, decode_upload, parse_any  # noqa: E402
from app.pipeline import analyze  # noqa: E402


def _split(text: str):
    lines = [ln for ln in text.splitlines() if ln.strip()]
    head = [ln for ln in lines if ln.startswith("#")]
    body = [ln for ln in lines if not ln.startswith("#")]
    return head, body[0], body[1:]


# ------------------------------------------------------------------ mutators

def m_identity(t): return t


def m_rename_columns(t):
    _, hdr, rows = _split(t)
    ren = {"Hugo_Symbol": "gene name", "Chromosome": "CHROM",
           "Start_Position": "Start Position", "Reference_Allele": "ref.allele",
           "Tumor_Seq_Allele2": "Alternate_Allele", "t_ref_count": "refReads",
           "t_alt_count": "altReads", "CONTEXT": "sequence context"}
    cols = [ren.get(c, c) for c in hdr.split("\t")]
    return "\n".join(["\t".join(cols)] + rows)


def m_comma_separated(t):
    _, hdr, rows = _split(t)
    return "\n".join(l.replace("\t", ",") for l in [hdr] + rows)


def m_semicolon_quoted(t):
    _, hdr, rows = _split(t)
    q = lambda l: ";".join(f'"{c}"' for c in l.split("\t"))
    return "\n".join(q(l) for l in [hdr] + rows)


def m_preamble(t):
    return "Exported by LabInfoSystem v3\nDo not edit\n\n" + t


def m_bom(t):
    return "\ufeff" + t


def m_crlf(t):
    return t.replace("\n", "\r\n")


def m_no_vaf(t):
    _, hdr, rows = _split(t)
    cols = hdr.split("\t")
    drop = {i for i, c in enumerate(cols)
            if c.lower() in ("t_ref_count", "t_alt_count", "vaf", "tumor_vaf",
                             "i_tumorvaf", "t_depth")}
    keep = lambda l: "\t".join(c for i, c in enumerate(l.split("\t")) if i not in drop)
    return "\n".join(keep(l) for l in [hdr] + rows)


def m_no_context(t):
    _, hdr, rows = _split(t)
    cols = hdr.split("\t")
    drop = {i for i, c in enumerate(cols)
            if c.lower() in ("context", "ref_context")}
    keep = lambda l: "\t".join(c for i, c in enumerate(l.split("\t")) if i not in drop)
    return "\n".join(keep(l) for l in [hdr] + rows)


def m_lying_context(t):
    """Context column shifted by one base: must be detected and discarded."""
    _, hdr, rows = _split(t)
    cols = [c.lower() for c in hdr.split("\t")]
    if "context" not in cols:
        return t
    ci = cols.index("context")
    out = []
    for r in rows:
        f = r.split("\t")
        if ci < len(f) and len(f[ci]) >= 3:
            f[ci] = f[ci][1:] + "A"
        out.append("\t".join(f))
    return "\n".join([hdr] + out)


def m_chr_prefix_grch38(t):
    _, hdr, rows = _split(t)
    cols = [c.lower() for c in hdr.split("\t")]
    ci = cols.index("chromosome") if "chromosome" in cols else 1
    bi = cols.index("ncbi_build") if "ncbi_build" in cols else None
    out = []
    for r in rows:
        f = r.split("\t")
        if ci < len(f):
            f[ci] = "chr" + f[ci]
        if bi is not None and bi < len(f):
            f[bi] = "GRCh38"
        out.append("\t".join(f))
    return "\n".join([hdr] + out)


def m_missing_required(t):
    _, hdr, rows = _split(t)
    cols = hdr.split("\t")
    drop = {i for i, c in enumerate(cols) if c.lower() == "reference_allele"}
    keep = lambda l: "\t".join(c for i, c in enumerate(l.split("\t")) if i not in drop)
    return "\n".join(keep(l) for l in [hdr] + rows)


def m_junk_rows(t):
    head, hdr, rows = _split(t)
    rng = random.Random(42)
    out = list(rows)
    for _ in range(20):
        i = rng.randrange(len(out) + 1)
        out.insert(i, rng.choice([
            "", "\t".join(["."] * len(hdr.split("\t"))),
            "NOTAGENE\tX\tnot_a_number\tA\tT",
            "\t".join(["N"] * len(hdr.split("\t"))),
        ]))
    return "\n".join(head + [hdr] + out)


def m_truncated(t):
    lines = t.splitlines()
    return "\n".join(lines[:max(3, len(lines) // 2)])[:-7]


def m_header_only(t):
    head, hdr, _ = _split(t)
    return "\n".join(head + [hdr])


def m_empty(t):
    return ""


def m_html(t):
    return "<!DOCTYPE html><html><body><h1>Not a MAF</h1></body></html>"


def m_two_samples(t):
    """Pretend a whole cohort file was uploaded."""
    head, hdr, rows = _split(t)
    cols = [c.lower() for c in hdr.split("\t")]
    if "tumor_sample_barcode" not in cols:
        hdr = hdr + "\tTumor_Sample_Barcode"
        rows = [r + ("\tSAMPLE_A" if i % 2 else "\tSAMPLE_B")
                for i, r in enumerate(rows)]
    else:
        si = cols.index("tumor_sample_barcode")
        out = []
        for i, r in enumerate(rows):
            f = r.split("\t")
            if si < len(f):
                f[si] = f"SAMPLE_{i % 3}"
            out.append("\t".join(f))
        rows = out
    return "\n".join(head + [hdr] + rows)


MUTATORS = [
    ("identity", m_identity),
    ("renamed columns", m_rename_columns),
    ("comma separated", m_comma_separated),
    ("semicolon + quoted", m_semicolon_quoted),
    ("preamble lines", m_preamble),
    ("utf-8 BOM", m_bom),
    ("CRLF line endings", m_crlf),
    ("no VAF or counts", m_no_vaf),
    ("no context column", m_no_context),
    ("context off by one", m_lying_context),
    ("chr prefix + GRCh38", m_chr_prefix_grch38),
    ("missing Reference_Allele", m_missing_required),
    ("junk rows injected", m_junk_rows),
    ("truncated mid-row", m_truncated),
    ("header only", m_header_only),
    ("empty file", m_empty),
    ("HTML page", m_html),
    ("multi-sample cohort file", m_two_samples),
]


def run_case(name: str, text: str, filename: str, full: bool) -> tuple[str, str]:
    try:
        if full:
            out = analyze(text, filename, {})
            n = out["input"].get("n_variants", 0)
            warns = out.get("warnings") or []
        else:
            vs = parse_any(text, filename)
            n = len(vs.variants)
            warns = vs.warnings
        return "OK", f"{n} variants, {len(warns)} warning(s)" + (
            f" | {warns[0][:90]}" if warns else "")
    except IngestError as exc:
        return "REFUSED", str(exc)[:120]
    except Exception as exc:  # noqa: BLE001 - this is what we are hunting
        traceback.print_exc()
        return "CRASH", f"{type(exc).__name__}: {exc}"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("source", nargs="?", default="demo/stage_unseen.maf")
    ap.add_argument("--dir", help="also run every .maf/.maf.gz in this directory unmangled")
    ap.add_argument("--full", action="store_true",
                    help="run the whole pipeline, not just the reader")
    args = ap.parse_args()

    crashes = 0
    base = Path(args.source).read_text(encoding="utf-8", errors="replace")
    print(f"mangling {args.source}\n")
    for name, fn in MUTATORS:
        status, detail = run_case(name, fn(base), "mangled.maf", args.full)
        crashes += status == "CRASH"
        print(f"  {status:8s} {name:26s} {detail}")

    # gzip upload path
    raw = gzip.compress(base.encode())
    try:
        text = decode_upload(raw, "sample.maf.gz")
        status, detail = run_case("gzip", text, "sample.maf.gz", args.full)
    except Exception as exc:  # noqa: BLE001
        status, detail, = "CRASH", f"{type(exc).__name__}: {exc}"
    crashes += status == "CRASH"
    print(f"  {status:8s} {'gzipped upload':26s} {detail}")

    if args.dir:
        print(f"\nreal files from {args.dir}")
        for p in sorted(Path(args.dir).glob("*.maf*")):
            raw = p.read_bytes()
            try:
                text = decode_upload(raw, p.name)
                status, detail = run_case(p.name, text, p.name, args.full)
            except Exception as exc:  # noqa: BLE001
                status, detail = "CRASH", f"{type(exc).__name__}: {exc}"
            crashes += status == "CRASH"
            print(f"  {status:8s} {p.name[:40]:42s} {detail}")

    print(f"\ncrashes: {crashes}")
    return 1 if crashes else 0


if __name__ == "__main__":
    raise SystemExit(main())
