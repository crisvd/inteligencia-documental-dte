"""Command line: validate, extract, crosscheck, generate, eval."""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

from . import evals
from .corpus import TODAY, doc_for, sample_xml_files, tamper_pdf_sample
from .crosscheck import cross_check
from .pdfgen import render_pdf
from .pdfread import extract_tolerant, pdf_text
from .pipeline import check_xml


def _today(s: str | None) -> date:
    return date.fromisoformat(s) if s else date.today()


def cmd_validate(a) -> int:
    seen: set = set()
    worst = 0
    for f in a.files:
        res = check_xml(Path(f).read_bytes(), today=_today(a.today), seen=seen)
        if res.status != "checked":
            print(f"REJECTED  {f}  {res.status}: {res.detail}")
            worst = 2
            continue
        for i, d in enumerate(res.docs, 1):
            codes = ", ".join(sorted(d.codes)) or "-"
            print(f"{d.verdict:11} {f}#{i}  tipo={d.dte.tipo} folio={d.dte.folio}  {codes}")
            worst = max(worst, 1 if d.verdict == "REVIEW" else 0)
    print("(CONSISTENT means internally consistent; the signature, CAF and SII state are NOT verified.)")
    return worst


def cmd_extract(a) -> int:
    print(json.dumps(extract_tolerant(pdf_text(Path(a.pdf).read_bytes())), indent=2, ensure_ascii=False))
    return 0


def cmd_crosscheck(a) -> int:
    res = check_xml(Path(a.xml).read_bytes(), today=_today(a.today))
    if res.status != "checked" or not res.docs:
        print(f"REJECTED  {a.xml}  {res.status}: {res.detail}")
        return 2
    cr = cross_check(res.docs[0].dte, extract_tolerant(pdf_text(Path(a.pdf).read_bytes())))
    print(cr.verdict)
    for f, x, p in cr.mismatched:
        print(f"  {f}: XML says {x!r}, PDF shows {p!r}")
    if cr.unreadable:
        print(f"  could not read from the PDF: {', '.join(cr.unreadable)}")
    return {"OK": 0, "REVIEW": 1, "MISMATCH": 1}[cr.verdict]


def cmd_generate(a) -> int:
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    for name, data in sample_xml_files().items():
        (out / name).write_bytes(data)
    (out / "factura_33_ok.pdf").write_bytes(render_pdf(doc_for(0)))
    (out / "factura_33_pdf_adulterado.pdf").write_bytes(tamper_pdf_sample())
    print(f"wrote {len(sample_xml_files()) + 2} files to {out}")
    return 0


def cmd_eval(a) -> int:
    r = evals.run_dev()
    print(evals.to_markdown(r))
    problems = evals.gate(r)
    for p in problems:
        print("GATE FAILED:", p, file=sys.stderr)
    return 1 if problems and a.gate else 0


def cmd_heldout(a) -> int:
    r = evals.run_heldout(force=a.force)
    print(evals.to_markdown(r))
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="dtedoc", description="Validate DTE XML, read printed PDFs, cross-check both.")
    sp = p.add_subparsers(dest="cmd", required=True)
    v = sp.add_parser("validate"); v.add_argument("files", nargs="+"); v.add_argument("--today", default=TODAY.isoformat())
    v.set_defaults(fn=cmd_validate)
    e = sp.add_parser("extract"); e.add_argument("pdf"); e.set_defaults(fn=cmd_extract)
    c = sp.add_parser("crosscheck"); c.add_argument("xml"); c.add_argument("pdf"); c.add_argument("--today", default=TODAY.isoformat())
    c.set_defaults(fn=cmd_crosscheck)
    g = sp.add_parser("generate"); g.add_argument("--out", default="data/sample"); g.set_defaults(fn=cmd_generate)
    ev = sp.add_parser("eval"); ev.add_argument("--gate", action="store_true"); ev.set_defaults(fn=cmd_eval)
    h = sp.add_parser("eval-heldout"); h.add_argument("--force", action="store_true"); h.set_defaults(fn=cmd_heldout)
    a = p.parse_args(argv)
    return a.fn(a)
