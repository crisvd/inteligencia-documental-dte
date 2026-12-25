"""Evaluations. Dev seeds are for building and tuning; held-out seeds are run ONCE (a lock file refuses a second run).

Four measurements, each against a baseline:
  1. validator: does each injected defect raise its code (and only that one)?  baseline: RUT + total check only
  2. extraction: field accuracy from the PDF text under SIMULATED scan noise.   baseline: exact-pattern regexes
  3. cross-check: is a PDF edited after the XML flagged?                        baselines: total-only compare; PDF arithmetic only
  4. XML security: are hostile documents refused?
"""
from __future__ import annotations

import hashlib
import json
import random
from pathlib import Path

from .corpus import DEFECTS, TODAY, defective, doc_for, duplicate_batch, hostile_payloads
from .crosscheck import cross_check, naive_cross_check, pdf_internal_consistent
from .model import Dte, truth_fields
from .noise import LEVELS, add_noise
from .pdfgen import render_pdf
from .pdfread import extract_naive, extract_tolerant, pdf_text
from .pipeline import check_xml
from .rut import make_rut
from .validate import expected_iva
from .xmlio import build_envio

ROOT = Path(__file__).resolve().parent.parent
REPORTS = ROOT / "reports"
DEV = dict(name="dev", doc_seeds=range(0, 60), defect_base=10_000, n_defect=5, n_dup=10)
HELD = dict(name="heldout", doc_seeds=range(1000, 1060), defect_base=50_000, n_defect=5, n_dup=10)
TAMPER_KINDS = ("total", "neto", "coherent", "folio", "rut_emisor", "fecha")


# ------------------------------------------------------------------ 1. validator

def _baseline_flags(d: Dte) -> bool:
    """A first attempt: RUT check digits and total == net + IVA. Nothing else."""
    from .rut import is_valid_rut
    if d.rut_emisor and not is_valid_rut(d.rut_emisor) or d.rut_receptor and not is_valid_rut(d.rut_receptor):
        return True
    return d.tipo != 34 and None not in (d.neto, d.iva, d.total) and d.neto + d.iva != d.total


def eval_validator(cfg: dict) -> dict:
    clean_flagged = 0
    clean_n = 0
    for s in cfg["doc_seeds"]:
        res = check_xml(build_envio([doc_for(s)]), today=TODAY)
        clean_n += 1
        clean_flagged += bool(res.docs[0].codes)
    per = {}
    for idx, name in enumerate(DEFECTS):
        det = exact = base = 0
        for j in range(cfg["n_defect"]):
            d, code = defective(cfg["defect_base"] + idx * 100 + j, name)
            res = check_xml(build_envio([d]), today=TODAY)
            codes = res.docs[0].codes if res.status == "checked" else set()
            det += code in codes
            exact += codes == {code}
            base += _baseline_flags(res.docs[0].dte)
        per[name] = dict(n=cfg["n_defect"], detected=det, exact=exact, baseline_detected=base)
    dup_det = 0
    for j in range(cfg["n_dup"]):
        res = check_xml(duplicate_batch(cfg["defect_base"] + 9000 + j), today=TODAY)
        dup_det += res.docs[0].codes == set() and res.docs[1].codes == {"DUPLICATE_FOLIO"}
    per["DUPLICATE_FOLIO"] = dict(n=cfg["n_dup"], detected=dup_det, exact=dup_det, baseline_detected=0)
    return dict(clean_n=clean_n, clean_false_flags=clean_flagged, defects=per)


# ------------------------------------------------------------------ 4. XML security

def eval_security() -> dict:
    out = {}
    for name, payload in hostile_payloads().items():
        res = check_xml(payload, today=TODAY)
        out[name] = res.status
    return dict(results=out, refused=sum(v == "REJECTED_UNSAFE" for v in out.values()), total=len(out))


# ------------------------------------------------------------------ 2. extraction

def _texts(cfg: dict) -> list[tuple[int, Dte, str]]:
    return [(s, d, pdf_text(render_pdf(d))) for s in cfg["doc_seeds"] for d in [doc_for(s)]]


def eval_extraction(cfg: dict, texts) -> dict:
    out = {}
    for lv in LEVELS:
        acc = {}
        for ename, fn in (("tolerant", extract_tolerant), ("naive", extract_naive)):
            ok = tot = full = 0
            by_field: dict[str, list[int]] = {}
            for s, d, text in texts:
                got = fn(add_noise(text, lv, s * 10 + lv))
                truth = truth_fields(d)
                good = [got[k] == v for k, v in truth.items()]
                for (k, _), g in zip(truth.items(), good):
                    by_field.setdefault(k, [0, 0])
                    by_field[k][0] += g
                    by_field[k][1] += 1
                ok, tot, full = ok + sum(good), tot + len(good), full + all(good)
            acc[ename] = dict(field_accuracy=round(ok / tot, 4), all_fields_correct=round(full / len(texts), 4),
                              by_field={k: round(a / b, 3) for k, (a, b) in by_field.items()})
        out[str(lv)] = acc
    return out


# ------------------------------------------------------------------ 3. cross-check

def tamper(d: Dte, kind: str, rng: random.Random) -> Dte:
    x = rng.randint(1, 90) * 1000
    if kind == "total":
        return d.with_(total=d.total + x)
    if kind == "neto":
        return d.with_(exento=(d.exento or 0) + x) if d.tipo == 34 else d.with_(neto=d.neto + x)
    if kind == "coherent":
        if d.tipo == 34:
            return d.with_(exento=d.exento + x, total=d.total + x)
        neto = d.neto + x
        iva = expected_iva(neto)
        return d.with_(neto=neto, iva=iva, total=neto + iva)
    if kind == "folio":
        return d.with_(folio=d.folio + rng.randint(1, 50))
    if kind == "rut_emisor":
        return d.with_(rut_emisor=make_rut(rng.randint(76_000_000, 77_999_999)))
    if kind == "fecha":
        from datetime import date, timedelta
        return d.with_(fecha=(date.fromisoformat(d.fecha) - timedelta(days=rng.randint(1, 20))).isoformat())
    raise ValueError(kind)


def eval_crosscheck(cfg: dict, texts) -> dict:
    tampered: dict[tuple[int, str], str] = {}
    for s, d, _ in texts:
        for kind in TAMPER_KINDS:
            tampered[(s, kind)] = pdf_text(render_pdf(tamper(d, kind, random.Random(s * 7 + len(kind)))))
    out = {}
    for lv in LEVELS:
        clean = dict(n=0, OK=0, REVIEW=0, MISMATCH=0, naive_flag=0, internal_flag=0)
        for s, d, text in texts:
            vals = extract_tolerant(add_noise(text, lv, s * 10 + lv))
            clean["n"] += 1
            clean[cross_check(d, vals).verdict] += 1
            nv = extract_naive(add_noise(text, lv, s * 10 + lv))
            clean["naive_flag"] += naive_cross_check(d, nv) != "OK"
            clean["internal_flag"] += not pdf_internal_consistent(vals)
        kinds = {}
        for kind in TAMPER_KINDS:
            n = flagged = mism = naive = internal = 0
            for s, d, _ in texts:
                t = tampered[(s, kind)]
                vals = extract_tolerant(add_noise(t, lv, s * 10 + lv))
                v = cross_check(d, vals).verdict
                n += 1
                flagged += v != "OK"
                mism += v == "MISMATCH"
                naive += naive_cross_check(d, extract_naive(add_noise(t, lv, s * 10 + lv))) != "OK"
                internal += not pdf_internal_consistent(vals)
            kinds[kind] = dict(n=n, flagged=flagged, mismatch=mism, naive_total_only=naive, pdf_arithmetic_only=internal)
        out[str(lv)] = dict(clean=clean, tampered=kinds)
    return out


# ------------------------------------------------------------------ driver

def run(cfg: dict) -> dict:
    texts = _texts(cfg)
    return dict(split=cfg["name"], doc_seeds=[cfg["doc_seeds"].start, cfg["doc_seeds"].stop - 1],
                validator=eval_validator(cfg), security=eval_security(),
                extraction=eval_extraction(cfg, texts), crosscheck=eval_crosscheck(cfg, texts))


def _pct(a: int, b: int) -> str:
    return f"{100 * a / b:.0f}%" if b else "-"


def to_markdown(r: dict) -> str:
    L = [f"# Evaluation: {r['split']} (document seeds {r['doc_seeds'][0]}..{r['doc_seeds'][1]})", "",
         "Scan noise is SIMULATED on the PDF text layer (no OCR engine was run). See the README for what that means.", ""]
    v = r["validator"]
    L += ["## 1. Validator", "", f"Clean documents flagged: {v['clean_false_flags']} of {v['clean_n']}.", "",
          "| Injected defect | detected | only that code | baseline (RUT + total only) |", "|---|---|---|---|"]
    for k, x in v["defects"].items():
        L.append(f"| {k} | {x['detected']}/{x['n']} | {x['exact']}/{x['n']} | {x['baseline_detected']}/{x['n']} |")
    s = r["security"]
    L += ["", f"## 4. XML security: {s['refused']} of {s['total']} hostile documents refused", "",
          "| Payload | Result |", "|---|---|"] + [f"| {k} | {x} |" for k, x in s["results"].items()]
    L += ["", "## 2. Field extraction from the PDF text (9 fields max per document)", "",
          "| Noise level | tolerant: field accuracy | tolerant: all fields right | naive: field accuracy | naive: all fields right |",
          "|---|---|---|---|---|"]
    for lv, x in r["extraction"].items():
        t, n = x["tolerant"], x["naive"]
        L.append(f"| {lv} | {t['field_accuracy']:.3f} | {t['all_fields_correct']:.3f} | {n['field_accuracy']:.3f} | {n['all_fields_correct']:.3f} |")
    L += ["", "Per-field accuracy of the tolerant extractor:", "", "| Noise level | " + " | ".join(
        next(iter(r["extraction"].values()))["tolerant"]["by_field"]) + " |", "|---|" + "---|" * len(
        next(iter(r["extraction"].values()))["tolerant"]["by_field"])]
    for lv, x in r["extraction"].items():
        L.append(f"| {lv} | " + " | ".join(f"{a:.2f}" for a in x["tolerant"]["by_field"].values()) + " |")
    L += ["", "## 3. PDF vs XML cross-check", ""]
    for lv, x in r["crosscheck"].items():
        c = x["clean"]
        L += [f"### Noise level {lv}", "",
              f"Untouched PDFs ({c['n']}): OK {c['OK']}, REVIEW {c['REVIEW']}, MISMATCH {c['MISMATCH']} "
              f"(baselines: total-only compare flags {c['naive_flag']}; PDF-arithmetic-only flags {c['internal_flag']}).", "",
              "| PDF edit | flagged (MISMATCH or REVIEW) | MISMATCH | baseline: total-only compare | baseline: PDF arithmetic only |",
              "|---|---|---|---|---|"]
        for k, y in x["tampered"].items():
            n = y["n"]
            L.append(f"| {k} | {_pct(y['flagged'], n)} | {_pct(y['mismatch'], n)} | {_pct(y['naive_total_only'], n)} | {_pct(y['pdf_arithmetic_only'], n)} |")
        L.append("")
    return "\n".join(L)


def gate(r: dict) -> list[str]:
    """Thresholds the dev run must keep meeting (CI). Set after measuring, not before."""
    bad = []
    v = r["validator"]
    if v["clean_false_flags"]:
        bad.append("validator flags clean documents")
    for k, x in v["defects"].items():
        if x["detected"] != x["n"] or x["exact"] != x["n"]:
            bad.append(f"validator misses or mislabels {k}")
    if r["security"]["refused"] != r["security"]["total"]:
        bad.append("a hostile XML was not refused")
    e = r["extraction"]
    if e["0"]["tolerant"]["field_accuracy"] < 1.0:
        bad.append("extraction is not perfect on clean PDFs")
    if e["2"]["tolerant"]["field_accuracy"] < 0.95:
        bad.append("tolerant extraction below 0.95 at noise level 2")
    for lv in ("1", "2", "3"):
        if e[lv]["tolerant"]["field_accuracy"] <= e[lv]["naive"]["field_accuracy"]:
            bad.append(f"tolerant extractor does not beat the naive one at level {lv}")
    c = r["crosscheck"]
    if c["0"]["clean"]["OK"] != c["0"]["clean"]["n"]:
        bad.append("cross-check flags clean PDFs at level 0")
    for k, y in c["0"]["tampered"].items():
        if y["mismatch"] != y["n"]:
            bad.append(f"cross-check misses tamper kind {k} on clean text")
    return bad


def write(r: dict) -> None:
    REPORTS.mkdir(exist_ok=True)
    (REPORTS / f"eval_{r['split']}.json").write_text(json.dumps(r, indent=2) + "\n", encoding="utf-8")
    (REPORTS / f"eval_{r['split']}.md").write_text(to_markdown(r) + "\n", encoding="utf-8")


def code_hash() -> str:
    h = hashlib.sha256()
    for p in sorted((ROOT / "dtedoc").glob("*.py")):
        h.update(p.read_bytes())
    return h.hexdigest()[:16]


def run_dev() -> dict:
    r = run(DEV)
    write(r)
    return r


def run_heldout(*, force: bool = False) -> dict:
    lock = REPORTS / "heldout.lock"
    if lock.exists() and not force:
        raise SystemExit(f"held-out set already used ({lock.read_text().strip()}). Refusing to run it again: "
                         "re-running after looking at it turns it into a dev set.")
    r = run(HELD)
    write(r)
    REPORTS.mkdir(exist_ok=True)
    lock.write_text(f"run once with code hash {code_hash()}, seeds {HELD['doc_seeds'].start}.."
                    f"{HELD['doc_seeds'].stop - 1}\n", encoding="utf-8")
    return r
