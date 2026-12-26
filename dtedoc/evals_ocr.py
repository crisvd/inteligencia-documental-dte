"""Evaluation with REAL OCR on rendered, degraded page images. Requires the optional extra (requirements-ocr.txt).

Two splits, as everywhere else in this repo: dev seeds are for building and tuning (including the OCR text adapter in
ocr.py); the held-out seeds are new, were never rendered or looked at before, and run ONCE (a lock refuses a second
run). Both extractor variants are measured in the same run: the unchanged tolerant extractor on raw OCR text, and the
same extractor behind the OCR adapter, plus the naive baseline.

Only this repo's own synthetic template is ever OCR-ed. Degradations are applied to the image by us.
"""
from __future__ import annotations

import hashlib
import json
import random
from pathlib import Path

from . import ocr
from .corpus import doc_for
from .crosscheck import cross_check, naive_cross_check, pdf_internal_consistent
from .evals import TAMPER_KINDS as _ALL_KINDS, tamper
from .model import truth_fields
from .pdfgen import render_pdf
from .pdfread import extract_naive, extract_tolerant, pdf_text

ROOT = Path(__file__).resolve().parent.parent
REPORTS = ROOT / "reports"
DEV = dict(name="ocr_dev", doc_seeds=range(0, 30))
HELD = dict(name="ocr_heldout", doc_seeds=range(2000, 2040))
KINDS = ("total", "coherent")   # an edited total, and an edit that keeps net + IVA = total
assert set(KINDS) <= set(_ALL_KINDS)

CONDITIONS = {
    "clean": dict(dpi=150),
    "blur": dict(dpi=150, blur=1.4),
    "noise": dict(dpi=150, noise=22.0),
    "skew": dict(dpi=150, skew=2.0),
    "lowdpi": dict(dpi=80),
    "jpeg": dict(dpi=150, jpeg=15),
    "hard": dict(dpi=100, blur=1.0, noise=14.0, skew=1.5, jpeg=30),
}


def page_text(pdf: bytes, cond: dict, seed: int) -> tuple[str, float]:
    img = ocr.render_image(pdf, cond["dpi"])
    sign = 1 if seed % 2 == 0 else -1
    img = ocr.degrade(img, blur=cond.get("blur", 0.0), noise=cond.get("noise", 0.0),
                      skew=sign * cond.get("skew", 0.0), jpeg=cond.get("jpeg", 0), seed=seed)
    return ocr.ocr_text(img)


def _acc(rows: list[tuple[dict, dict]]) -> dict:
    ok = tot = full = 0
    by: dict[str, list[int]] = {}
    for got, truth in rows:
        good = [got[k] == v for k, v in truth.items()]
        for (k, _), g in zip(truth.items(), good):
            by.setdefault(k, [0, 0])
            by[k][0] += g
            by[k][1] += 1
        ok, tot, full = ok + sum(good), tot + len(good), full + all(good)
    return dict(field_accuracy=round(ok / tot, 4), all_fields_correct=round(full / len(rows), 4),
                by_field={k: round(a / b, 3) for k, (a, b) in by.items()})


def run(cfg: dict) -> dict:
    seeds = list(cfg["doc_seeds"])
    docs = {s: doc_for(s) for s in seeds}
    pdfs = {s: render_pdf(docs[s]) for s in seeds}
    tampered = {(s, k): render_pdf(tamper(docs[s], k, random.Random(s * 7 + len(k)))) for s in seeds for k in KINDS}
    out = {}
    for cname, cond in CONDITIONS.items():
        raw, ada, nai, conf = {}, {}, {}, []
        for s in seeds:
            text, c = page_text(pdfs[s], cond, s)
            conf.append(c)
            raw[s], ada[s], nai[s] = extract_tolerant(text), extract_tolerant(ocr.adapt(text)), extract_naive(text)
        extraction = {
            "tolerant_raw": _acc([(raw[s], truth_fields(docs[s])) for s in seeds]),
            "tolerant_adapted": _acc([(ada[s], truth_fields(docs[s])) for s in seeds]),
            "naive": _acc([(nai[s], truth_fields(docs[s])) for s in seeds]),
        }
        clean = {v: dict(OK=0, REVIEW=0, MISMATCH=0) for v in ("raw", "adapted")}
        clean["n"], clean["naive_flag"], clean["internal_flag"] = len(seeds), 0, 0
        for s in seeds:
            clean["raw"][cross_check(docs[s], raw[s]).verdict] += 1
            clean["adapted"][cross_check(docs[s], ada[s]).verdict] += 1
            clean["naive_flag"] += naive_cross_check(docs[s], nai[s]) != "OK"
            clean["internal_flag"] += not pdf_internal_consistent(ada[s])
        tam = {}
        for k in KINDS:
            r = dict(n=len(seeds), raw_flagged=0, raw_mismatch=0, adapted_flagged=0, adapted_mismatch=0,
                     naive_total_only=0, pdf_arithmetic_only=0)
            for s in seeds:
                text, _ = page_text(tampered[(s, k)], cond, s)
                a = extract_tolerant(ocr.adapt(text))
                v_raw = cross_check(docs[s], extract_tolerant(text)).verdict
                v_ada = cross_check(docs[s], a).verdict
                r["raw_flagged"] += v_raw != "OK"
                r["raw_mismatch"] += v_raw == "MISMATCH"
                r["adapted_flagged"] += v_ada != "OK"
                r["adapted_mismatch"] += v_ada == "MISMATCH"
                r["naive_total_only"] += naive_cross_check(docs[s], extract_naive(text)) != "OK"
                r["pdf_arithmetic_only"] += not pdf_internal_consistent(a)
            tam[k] = r
        out[cname] = dict(condition=cond, mean_ocr_confidence=round(sum(conf) / len(conf), 3), extraction=extraction,
                          crosscheck=dict(clean=clean, tampered=tam))
    return dict(split=cfg["name"], doc_seeds=[seeds[0], seeds[-1]], engine=ocr.engine_version(), conditions=out,
                engine_calls=dict(ocr.STATS), template="one synthetic template (Helvetica 11 pt, black on white)")


def _pct(a: int, b: int) -> str:
    return f"{100 * a / b:.0f}%"


def to_markdown(r: dict) -> str:
    L = [f"# OCR evaluation: {r['split']} (document seeds {r['doc_seeds'][0]}..{r['doc_seeds'][1]})", "",
         f"Engine: {r['engine']}, CPU, offline. REAL OCR on rendered page images; the degradations are applied by us "
         f"to a perfect rendering. Template: {r['template']}. Not evidence about real scans.", "",
         "## 1. Field extraction (field accuracy; all fields right in brackets)", "",
         "| Condition | OCR confidence | tolerant extractor, raw OCR text | tolerant extractor + OCR adapter | naive regexes |",
         "|---|---|---|---|---|"]
    for c, x in r["conditions"].items():
        e = x["extraction"]
        f = lambda k: f"{e[k]['field_accuracy']:.3f} ({e[k]['all_fields_correct']:.2f})"  # noqa: E731
        L.append(f"| {c} | {x['mean_ocr_confidence']:.2f} | {f('tolerant_raw')} | {f('tolerant_adapted')} | {f('naive')} |")
    L += ["", "Per-field accuracy, tolerant extractor + adapter:", ""]
    fields = list(next(iter(r["conditions"].values()))["extraction"]["tolerant_adapted"]["by_field"])
    L += ["| Condition | " + " | ".join(fields) + " |", "|---|" + "---|" * len(fields)]
    for c, x in r["conditions"].items():
        L.append(f"| {c} | " + " | ".join(f"{v:.2f}" for v in x["extraction"]["tolerant_adapted"]["by_field"].values()) + " |")
    L += ["", "## 2. PDF vs XML cross-check on OCR text", ""]
    L += ["| Condition | untouched PDFs falsely flagged (raw / adapted) | edited total caught (raw / adapted) | "
          "coherent edit caught (raw / adapted) | edited total: baseline total-only | coherent edit: baseline PDF arithmetic |",
          "|---|---|---|---|---|---|"]
    for c, x in r["conditions"].items():
        cl = x["crosscheck"]["clean"]
        n = cl["n"]
        fa_raw, fa_ada = n - cl["raw"]["OK"], n - cl["adapted"]["OK"]
        t, h = x["crosscheck"]["tampered"]["total"], x["crosscheck"]["tampered"]["coherent"]
        L.append(f"| {c} | {fa_raw}/{n} / {fa_ada}/{n} | {_pct(t['raw_flagged'], t['n'])} / {_pct(t['adapted_flagged'], t['n'])} | "
                 f"{_pct(h['raw_flagged'], h['n'])} / {_pct(h['adapted_flagged'], h['n'])} | "
                 f"{_pct(t['naive_total_only'], t['n'])} | {_pct(h['pdf_arithmetic_only'], h['n'])} |")
    L += ["", "Untouched-PDF breakdown with the adapter (OK / REVIEW / MISMATCH):", ""]
    for c, x in r["conditions"].items():
        a = x["crosscheck"]["clean"]["adapted"]
        L.append(f"- {c}: {a['OK']} / {a['REVIEW']} / {a['MISMATCH']}")
    ec = r.get("engine_calls", {})
    L += ["", f"Engine calls not served from the cache in this run: {ec.get('calls', 0)}"
              + (f" ({ec['seconds'] / ec['calls']:.2f} s per page on this machine)" if ec.get("calls") else "") + ".", ""]
    return "\n".join(L)


def gate(r: dict) -> list[str]:
    """Loose floors for CI (OCR output differs a little between platforms). Set after measuring dev, not before."""
    bad = []
    c = r["conditions"]
    if c["clean"]["extraction"]["tolerant_adapted"]["field_accuracy"] < 0.95:
        bad.append("clean OCR extraction below 0.95")
    cl = c["clean"]["crosscheck"]
    t = cl["tampered"]["total"]
    if t["adapted_flagged"] < t["n"] * 0.9:
        bad.append("edited totals caught in under 90% of clean pages")
    return bad


def write(r: dict) -> None:
    REPORTS.mkdir(exist_ok=True)
    (REPORTS / f"{r['split']}.json").write_text(json.dumps(r, indent=2) + "\n", encoding="utf-8")
    (REPORTS / f"{r['split']}.md").write_text(to_markdown(r) + "\n", encoding="utf-8")


def code_hash() -> str:
    h = hashlib.sha256()
    for name in ("ocr.py", "evals_ocr.py", "pdfread.py", "crosscheck.py", "pdfgen.py", "corpus.py", "evals.py"):
        h.update((ROOT / "dtedoc" / name).read_bytes())
    return h.hexdigest()[:16]


def run_dev() -> dict:
    r = run(DEV)
    write(r)
    return r


def run_heldout(*, force: bool = False) -> dict:
    lock = REPORTS / "ocr_heldout.lock"
    if lock.exists() and not force:
        raise SystemExit(f"OCR held-out set already used ({lock.read_text().strip()}). Refusing to run it again: "
                         "re-running after looking at it turns it into a dev set.")
    r = run(HELD)
    write(r)
    lock.write_text(f"run once with code hash {code_hash()}, engine {ocr.engine_version()}, seeds "
                    f"{HELD['doc_seeds'].start}..{HELD['doc_seeds'].stop - 1}\n", encoding="utf-8")
    return r
