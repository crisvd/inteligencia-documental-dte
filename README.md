# inteligencia-documental-dte: Chilean e-invoice (DTE) documents, XML first, PDF second, and a check that they agree

![CI](https://github.com/crisvd/inteligencia-documental-dte/actions/workflows/ci.yml/badge.svg)
![Python](https://img.shields.io/badge/python-3.12-blue)
![Cost](https://img.shields.io/badge/runs%20at-%240-green)

Resumen en español: [README.es.md](README.es.md)

## The problem

A Chilean electronic invoice (DTE) travels as **XML** (the legal record, with a stamp and a signature) and as a **PDF** that a person opens and approves. Accounts-payable teams usually read the PDF. That is where two things go wrong: reading a PDF or a scan is lossy, and **nothing guarantees the PDF shows what the XML says**. If someone edits an amount in the PDF, the person approving never sees the XML.

This repository is the document-intelligence layer that sits between the two, built on the ideas of [`facturas-chile`](https://github.com/crisvd/facturas-chile) (the model extracts, code validates, humans decide on doubt) and applied to the real shape of a DTE:

```text
 DTE XML ──► parse (defusedxml: no DTD, no entities) ──► validate (RUT, totals, IVA, dates, TED, folio, duplicates)
                                                                  │
 printed PDF ──► text layer ──► extract fields ──────────────────┴──► cross-check XML vs PDF ──► OK | MISMATCH | REVIEW
```

**House rules:** the XML is the record; the PDF is only evidence to compare against it. A field that could not be read is *unknown*, never zero and never a match. Nothing is auto-approved on doubt, and no model is involved anywhere: this is deterministic code.

## What is and is not implemented from the SII format

This is the part that matters most to a reader who knows the real format.

| Piece of the real DTE | Here |
|---|---|
| Element names and nesting: `EnvioDTE > SetDTE > Caratula, DTE > Documento > Encabezado (IdDoc, Emisor, Receptor, Totales), Detalle, Referencia, TED` | **Implemented**, read and written, with the SII namespace and ISO-8859-1 encoding |
| Types 33, 34, 39, 56, 61, `TasaIVA` as `19.00`, `IndExe`, `MntExe` | **Implemented** |
| RUT with modulo-11 check digit; generic boleta receiver `66666666-6` | **Implemented** |
| TED: `RE, TD, F, FE, RR, MNT` must agree with the header; folio must lie inside the CAF range `D..H` | **Implemented** as consistency checks |
| Validation against the official XSD files | **Not done.** Required-element and integer checks are written by hand and cover only what is listed in `docs/CONFIGURATION.md` |
| XMLDSig signature (`ds:Signature`) | **Presence only.** Never verified; every report says `SIGNATURE_NOT_VERIFIED` |
| TED/CAF RSA signatures, the SII's CAF authority | **Not verified.** The generated CAF, keys and signatures are placeholders |
| Real status at the SII (accepted, rejected, "acuse de recibo") | **Out of scope.** No network access of any kind |
| PDF417 barcode on the printed form | **Not drawn, not read** |
| Other types (guía de despacho 52, exportación 110...) | Reported as `UNSUPPORTED_TIPO` for a human |

So "CONSISTENT" in this tool means *internally consistent*. It is **not** "valid at the SII".

## Try it (no keys, no cost, no network)

```text
$ python -m dtedoc validate data/sample/*.xml
REJECTED  data/sample/ataque_xxe.xml  REJECTED_UNSAFE: DTDForbidden: DTD/entity/external reference refused
CONSISTENT  data/sample/factura_33_folio_duplicado.xml#1  tipo=33 folio=3046  -
REVIEW      data/sample/factura_33_folio_duplicado.xml#2  tipo=33 folio=3046  DUPLICATE_FOLIO
CONSISTENT  data/sample/factura_33_ok.xml#1  tipo=33 folio=2934  -
REVIEW      data/sample/factura_33_rut_invalido.xml#1  tipo=33 folio=739  RUT_EMISOR_INVALID
REVIEW      data/sample/factura_33_total_mismatch.xml#1  tipo=33 folio=4948  TOTAL_MISMATCH

$ python -m dtedoc crosscheck data/sample/factura_33_ok.xml data/sample/factura_33_pdf_adulterado.pdf
MISMATCH
  total: XML says 641767, PDF shows 891767
```

```bash
pip install -r requirements.txt          # reportlab, pymupdf, defusedxml
python -m unittest discover -s tests -t .
python -m dtedoc eval --gate             # dev evaluation, fails if a threshold is missed
python -m dtedoc generate --out data/sample
```

## What is validated (plain code, `dtedoc/validate.py`)

`RUT_EMISOR_INVALID`, `RUT_RECEPTOR_INVALID`, `IVA_MISMATCH` (19% of net, integer half-up, ±1 peso), `TOTAL_MISMATCH`, `IVA_ON_EXEMPT`, `DETAIL_SUM_MISMATCH` (lines vs totals), `ITEM_ARITHMETIC` (qty x price), `DATE_INVALID` / `DATE_FUTURE` / `DATE_TOO_OLD`, `DUPLICATE_FOLIO` (issuer + type + folio, per batch), `REFERENCIA_MISSING` (notes 56/61), `TED_MISSING`, `TED_MISMATCH`, `FOLIO_OUT_OF_RANGE`, `SIGNATURE_MISSING`, `UNSUPPORTED_TIPO`, `TASA_UNEXPECTED`, `NEGATIVE_AMOUNT`, `STRUCTURE_INVALID`, plus `XML_UNSAFE` / `REJECTED_MALFORMED` for files that never get parsed.

## What was measured

Everything below is on a **synthetic** corpus generated from a seed (`dtedoc/corpus.py`). The corpus has 60 documents per split (types 33, 34, 39, 56, 61); the dev split (seeds 0-59) was used to build and tune; the held-out split (seeds 1000-1059) was run **once**, and a lock file refuses a second run. Full tables: [`reports/eval_dev.md`](reports/eval_dev.md) and [`reports/eval_heldout.md`](reports/eval_heldout.md).

**Scan noise is simulated, not measured.** No OCR engine is installed in this environment, so OCR was **not exercised**. The PDFs are real (made with reportlab, read with PyMuPDF), but "noise" is applied afterwards to their text layer: look-alike characters (`0`↔`O`, `1`↔`l`, `5`↔`S`, `8`↔`B`), lost or changed thousands separators, stripped accents, lower-casing, and at level 3 also dropped lines, glued lines and a few digit-for-digit swaps (`6`↔`8`, `3`↔`8`...). The tolerant extractor was written against that same model, so its level 1-2 results are *expected* to be perfect and say little about real scans.

| Measurement | Result (held-out; dev was the same within a few points) |
|---|---|
| Validator: each of 18 injected defect types is detected, and raises only its own code | 18 of 18 types detected, none mislabelled; 0 of 60 clean documents flagged. A baseline that only checks RUT digits and `net + IVA = total` catches 3 of 18 |
| Hostile XML (file XXE, HTTP XXE, billion laughs, external DTD, 5 MB document) | 5 of 5 refused before parsing; 3,000 random byte mutations of a valid file never raised |
| Field extraction, field accuracy at noise 0 / 1 / 2 / 3 | tolerant **1.000 / 1.000 / 1.000 / 0.894**; naive exact-pattern baseline **1.000 / 0.957 / 0.370 / 0.202** |
| Extraction, *every* field of the document right, at noise 3 | tolerant 0.38; naive 0.00 |
| Cross-check, PDF edited after the XML, noise 0-2 | all 6 edit kinds (total, net, coherent amounts, folio, issuer RUT, date) flagged **100%**; 0 of 60 untouched PDFs flagged |
| Cross-check at noise 3 | 90-100% reported as MISMATCH, 100% flagged at all (the rest become REVIEW). **But 37 of 60 untouched PDFs are also flagged** (24 REVIEW, 13 MISMATCH on the held-out split): at that damage level the tool cannot tell a damaged scan from an altered document and sends the case to a person |
| Baseline: compare only the total | catches 0% of folio / RUT / date edits and a net-only edit, and misses 45-73% of total edits at noise 2-3 because it passes silently when the total is unreadable |
| Baseline: judge the PDF by its own arithmetic | catches a total-only edit, but **0% of an edit that changes net, IVA and total consistently** (the cross-check catches 100%) |

## Findings worth keeping

- **Comparing two sources is stronger than checking one for consistency.** A forger who edits net, IVA and total together passes every arithmetic rule on the PDF; only the XML exposes it.
- **Unreadable has to be its own answer.** The "compare only the total" baseline looks harmless on clean documents (0 false flags) because it answers OK when it cannot read. That is exactly why it misses most edits once the text is damaged.
- **The tolerant extractor never repairs amounts with arithmetic** (e.g. "total must be net + IVA, so fix it"): that would silently cancel the evidence of tampering. Its only repair is the RUT check digit, accepted only when exactly one single-character fix yields a valid RUT.
- **A fuzz test found a crash** (a corrupted encoding declaration raised `LookupError` out of the parser). It is now a rejected file and is covered by tests.

## Honest limits

- **All data is synthetic and generated by the same author as the validator and the extractor.** 18 of 18 defects detected means the rules fire as designed on defects I thought of, not that they cover real-world problems. No real DTE, RUT or company was used; random RUT bodies carry a valid check digit and could coincide with a real RUT by chance.
- **OCR was not run.** Real scans bring skew, blur, stamps over text, multi-column layouts and engine-specific errors that this noise model does not imitate. The printed layout is also one fixed template; real issuers' PDFs differ (the extractor is label-anchored, so a different template would need new patterns).
- **No cryptography is verified** (XMLDSig, TED, CAF), no XSD validation, no SII lookups, no barcode. A document that passes here can still be rejected by the SII.
- **Held-out ≈ dev is weak evidence of generalisation** here, because both come from the same generator. The held-out split was run once; `reports/heldout.lock` records the hash of the package code that was evaluated, and `dtedoc/` was not changed afterwards.
- Duplicate detection is per batch (in memory), not against a database of everything ever received.
- Money is integer pesos; amounts are not checked against the issuer's real data, nor RUTs against the SII's taxpayer list.
- At noise level 3 more than half of untouched PDFs go to a human; the repository measures that cost rather than hiding it.

## Layout

```text
dtedoc/   rut.py, model.py, xmlio.py (read/write XML), validate.py, pdfgen.py, pdfread.py (tolerant + naive),
          noise.py (simulated), crosscheck.py, corpus.py (synthetic data and defects), pipeline.py, evals.py, cli.py
tests/    test_dtedoc.py (39 tests, ~3 s)
data/sample/   a few XML and PDF files, reproducible with `python -m dtedoc generate`
reports/  eval_dev.*, eval_heldout.*, heldout.lock
docs/     DECISIONS.md, CONFIGURATION.md, enterprise-qa.md, risk-matrix.md
```

About 1,475 lines of package code and 312 of tests. See [AI-USAGE.md](AI-USAGE.md) for how the AI assistant was used.
