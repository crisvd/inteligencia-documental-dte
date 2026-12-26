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
from .sig import CRYPTO_CODES, NOT_SIG, NOT_TED, OK_SIG, OK_TED, load_trust


def _today(s: str | None) -> date:
    return date.fromisoformat(s) if s else date.today()


def _crypto_note(d) -> str:
    codes = {i.code for i in d.issues}
    failed = sorted(c for c in codes if c in CRYPTO_CODES)
    sig = OK_SIG if OK_SIG in codes else NOT_SIG if NOT_SIG in codes else "-"
    ted = OK_TED if OK_TED in codes else NOT_TED if NOT_TED in codes else "-"
    return f"sig={sig} ted={ted}" + (f" FAILED={','.join(failed)}" if failed else "")


def cmd_validate(a) -> int:
    seen: set = set()
    worst = 0
    trust = load_trust(a.trust) if a.trust else None
    for f in a.files:
        res = check_xml(Path(f).read_bytes(), today=_today(a.today), seen=seen, trust=trust)
        if res.status != "checked":
            print(f"REJECTED  {f}  {res.status}: {res.detail}")
            worst = 2
            continue
        for i, d in enumerate(res.docs, 1):
            codes = ", ".join(sorted(d.codes)) or "-"
            print(f"{d.verdict:11} {f}#{i}  tipo={d.dte.tipo} folio={d.dte.folio}  {codes}  [{_crypto_note(d)}]")
            worst = max(worst, 1 if d.verdict == "REVIEW" else 0)
    if trust is None:
        print("(CONSISTENT means internally consistent; the signature, CAF and SII state are NOT verified.)")
    else:
        print("(Signatures were verified against the trust anchors you supplied. This repo only makes TEST anchors: "
              "nothing here is validated by the real SII.)")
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


def cmd_sign_demo(a) -> int:
    """Write signed synthetic DTEs and the PUBLIC test trust anchors. Private keys stay in memory and are discarded."""
    from lxml import etree
    from .sig import lxml_parse
    from .testpki import TestPki, build_signed
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    pki = TestPki.create()
    pki.export_trust(out / "trust")
    good = build_signed([doc_for(0), doc_for(2)], pki)
    (out / "firmado_ok.xml").write_bytes(good)
    root = lxml_parse(good)
    total = root.xpath("//*[local-name()='MntTotal']")[0]
    total.text = str(int(total.text) + 250_000)
    (out / "firmado_total_adulterado.xml").write_bytes(etree.tostring(root, encoding="ISO-8859-1", xml_declaration=True))
    print(f"wrote 2 signed files and the public test trust anchors to {out}")
    print(f"try: python -m dtedoc validate --trust {out / 'trust'} {out / 'firmado_ok.xml'} {out / 'firmado_total_adulterado.xml'}")
    return 0


def cmd_eval_crypto(a) -> int:
    from . import sigeval
    r = sigeval.run()
    sigeval.write(r)
    print(sigeval.to_markdown(r))
    bad = sum(v["false_rejects"] for v in r["legit"].values()) + sum(v["accepted"] for v in r["attacks"]["families"].values())
    return 1 if bad and a.gate else 0


def _need_ocr() -> None:
    from . import ocr
    if not ocr.available():
        raise SystemExit("OCR extra not installed: pip install -r requirements-ocr.txt (everything else works without it)")


def cmd_eval_ocr(a) -> int:
    _need_ocr()
    from . import evals_ocr
    r = evals_ocr.run_dev()
    print(evals_ocr.to_markdown(r))
    problems = evals_ocr.gate(r)
    for p in problems:
        print("GATE FAILED:", p, file=sys.stderr)
    return 1 if problems and a.gate else 0


def cmd_eval_ocr_heldout(a) -> int:
    _need_ocr()
    from . import evals_ocr
    r = evals_ocr.run_heldout(force=a.force)
    print(evals_ocr.to_markdown(r))
    return 0


def cmd_ocr(a) -> int:
    """OCR one PDF page image and print the extracted fields (needs the OCR extra)."""
    _need_ocr()
    from . import ocr
    img = ocr.render_image(Path(a.pdf).read_bytes(), a.dpi)
    text, conf = ocr.ocr_text(img, use_cache=False)
    if a.show_text:
        print(text)
        print(f"-- mean confidence {conf:.2f}")
    print(json.dumps(extract_tolerant(ocr.adapt(text)), indent=2, ensure_ascii=False))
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
    v.add_argument("--trust", help="folder with ca.pem and caf_authority.pem: verify signatures against them")
    v.set_defaults(fn=cmd_validate)
    e = sp.add_parser("extract"); e.add_argument("pdf"); e.set_defaults(fn=cmd_extract)
    c = sp.add_parser("crosscheck"); c.add_argument("xml"); c.add_argument("pdf"); c.add_argument("--today", default=TODAY.isoformat())
    c.set_defaults(fn=cmd_crosscheck)
    g = sp.add_parser("generate"); g.add_argument("--out", default="data/sample"); g.set_defaults(fn=cmd_generate)
    sd = sp.add_parser("sign-demo"); sd.add_argument("--out", default="work/signed"); sd.set_defaults(fn=cmd_sign_demo)
    ec = sp.add_parser("eval-crypto"); ec.add_argument("--gate", action="store_true"); ec.set_defaults(fn=cmd_eval_crypto)
    eo = sp.add_parser("eval-ocr"); eo.add_argument("--gate", action="store_true"); eo.set_defaults(fn=cmd_eval_ocr)
    eh = sp.add_parser("eval-ocr-heldout"); eh.add_argument("--force", action="store_true"); eh.set_defaults(fn=cmd_eval_ocr_heldout)
    oc = sp.add_parser("ocr"); oc.add_argument("pdf"); oc.add_argument("--dpi", type=int, default=150)
    oc.add_argument("--show-text", action="store_true"); oc.set_defaults(fn=cmd_ocr)
    ev = sp.add_parser("eval"); ev.add_argument("--gate", action="store_true"); ev.set_defaults(fn=cmd_eval)
    h = sp.add_parser("eval-heldout"); h.add_argument("--force", action="store_true"); h.set_defaults(fn=cmd_heldout)
    a = p.parse_args(argv)
    return a.fn(a)
