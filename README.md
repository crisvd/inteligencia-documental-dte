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
              └─ optional, with trust anchors: verify XMLDSig + TED/CAF signatures (lxml c14n, cryptography)       │
                                                                                                                   │
 printed PDF ──► text layer ─┐                                                                                     │
 page image  ──► OCR (opt.) ─┴─► extract fields ───────────────────────────────────────► cross-check XML vs PDF ──► OK | MISMATCH | REVIEW
```

**House rules:** the XML is the record; the PDF is only evidence to compare against it. A field that could not be read is *unknown*, never zero and never a match. Nothing is auto-approved on doubt, and no model is involved at runtime: this is deterministic code.

## What is and is not implemented from the SII format

This is the part that matters most to a reader who knows the real format.

| Piece of the real DTE | Here |
|---|---|
| Element names and nesting: `EnvioDTE > SetDTE > Caratula, DTE > Documento > Encabezado (IdDoc, Emisor, Receptor, Totales), Detalle, Referencia, TED` | **Implemented**, read and written, with the SII namespace and ISO-8859-1 encoding |
| Types 33, 34, 39, 56, 61, `TasaIVA` as `19.00`, `IndExe`, `MntExe` | **Implemented** |
| RUT with modulo-11 check digit; generic boleta receiver `66666666-6` | **Implemented** |
| TED: `RE, TD, F, FE, RR, MNT` must agree with the header; folio must lie inside the CAF range `D..H` | **Implemented** as consistency checks |
| Validation against the official XSD files | **Not done.** Required-element and integer checks are written by hand and cover only what is listed in `docs/CONFIGURATION.md` |
| XMLDSig signature of the `DTE` (RSA-SHA1 / SHA-256, c14n, certificate chain, wrapping and URI defences) | **Implemented, verified only against anchors you supply.** This repo makes self-generated **test** keys; success is `SIGNATURE_VERIFIED_AGAINST_TEST_KEY`. With no anchors it stays `SIGNATURE_NOT_VERIFIED` |
| TED `FRMT` (CAF key over `DD`) and CAF `FRMA` (CAF authority over `DA`) | **Implemented against test keys**, same codes (`TED_VERIFIED_AGAINST_TEST_KEY` / `TED_NOT_VERIFIED`). The exact byte string the SII signs for `DD` is modelled from its public description, **not** checked against a real stamp |
| A real SII CAF and a real digital certificate | **Not available at zero cost**, so nothing here validates against the real SII or its real trust chain. Revocation, CAF authorisation dates and the envelope-level `SetDTE` signature are not checked |
| Real status at the SII (accepted, rejected, "acuse de recibo") | **Out of scope.** No network access of any kind |
| PDF417 barcode on the printed form | **Not drawn, not read** |
| Other types (guía de despacho 52, exportación 110...) | Reported as `UNSUPPORTED_TIPO` for a human |

So "CONSISTENT" in this tool means *internally consistent*. It is **not** "valid at the SII", and `..._AGAINST_TEST_KEY` is **not** "authentic".

## Try it (no keys, no cost, no network)

```text
$ python -m dtedoc validate data/sample/*.xml
REJECTED  data/sample/ataque_xxe.xml  REJECTED_UNSAFE: DTDForbidden: DTD/entity/external reference refused
CONSISTENT  data/sample/factura_33_ok.xml#1  tipo=33 folio=2934  -  [sig=SIGNATURE_NOT_VERIFIED ted=TED_NOT_VERIFIED]
REVIEW      data/sample/factura_33_rut_invalido.xml#1  tipo=33 folio=739  RUT_EMISOR_INVALID  [sig=SIGNATURE_NOT_VERIFIED ...]
...
$ python -m dtedoc crosscheck data/sample/factura_33_ok.xml data/sample/factura_33_pdf_adulterado.pdf
MISMATCH
  total: XML says 641767, PDF shows 891767

$ python -m dtedoc sign-demo --out work/signed          # makes TEST anchors in memory, writes signed XML + public anchors only
$ python -m dtedoc validate --trust work/signed/trust work/signed/firmado_ok.xml work/signed/firmado_total_adulterado.xml
CONSISTENT  ...firmado_ok.xml#1   tipo=33 folio=2934  -  [sig=SIGNATURE_VERIFIED_AGAINST_TEST_KEY ted=TED_VERIFIED_AGAINST_TEST_KEY]
REVIEW      ...firmado_total_adulterado.xml#1  ...  SIGNATURE_INVALID, TED_MISMATCH, TOTAL_MISMATCH  [... FAILED=SIGNATURE_INVALID]
```

```bash
pip install -r requirements.txt                      # reportlab, pymupdf, defusedxml, cryptography, lxml
python -m unittest discover -s tests -t .            # 78 tests; 9 skip with a marker without the extras
python -m dtedoc eval --gate                         # simulated-noise evaluation, fails if a threshold is missed
python -m dtedoc eval-crypto --gate                  # signature layer: genuine documents, attacks, mutation analysis
pip install -r requirements-ocr.txt                  # optional: RapidOCR (about 150 MB with OpenCV and onnxruntime)
python -m dtedoc ocr data/sample/factura_33_ok.pdf --show-text
python -m dtedoc eval-ocr --gate                     # real OCR on degraded page images (dev split)
pip install -r requirements-interop.txt              # optional: signxml, an independent XMLDSig library used by two tests
```

## What is validated (plain code, `dtedoc/validate.py`)

`RUT_EMISOR_INVALID`, `RUT_RECEPTOR_INVALID`, `IVA_MISMATCH` (19% of net, integer half-up, ±1 peso), `TOTAL_MISMATCH`, `IVA_ON_EXEMPT`, `DETAIL_SUM_MISMATCH` (lines vs totals), `ITEM_ARITHMETIC` (qty x price), `DATE_INVALID` / `DATE_FUTURE` / `DATE_TOO_OLD`, `DUPLICATE_FOLIO` (issuer + type + folio, per batch), `REFERENCIA_MISSING` (notes 56/61), `TED_MISSING`, `TED_MISMATCH`, `FOLIO_OUT_OF_RANGE`, `SIGNATURE_MISSING`, `UNSUPPORTED_TIPO`, `TASA_UNEXPECTED`, `NEGATIVE_AMOUNT`, `STRUCTURE_INVALID`, plus `XML_UNSAFE` / `REJECTED_MALFORMED` for files that never get parsed. With trust anchors: `SIGNATURE_INVALID`, `SIGNATURE_UNTRUSTED`, `SIGNATURE_CERT_INVALID`, `SIGNATURE_STRUCTURE_REJECTED`, `TED_SIGNATURE_INVALID`, `CAF_SIGNATURE_INVALID`, `CAF_MISMATCH` (table in `docs/CONFIGURATION.md`).

## What was measured

Everything below is on **synthetic** data generated from a seed (`dtedoc/corpus.py`). Three independent measurements.

### 1. Simulated scan noise (text layer), the original evaluation

60 documents per split (types 33, 34, 39, 56, 61); dev seeds 0-59 to build and tune; held-out seeds 1000-1059 run **once** (a lock refuses a second run). Full tables: [`reports/eval_dev.md`](reports/eval_dev.md), [`reports/eval_heldout.md`](reports/eval_heldout.md). The PDFs are real (reportlab, PyMuPDF) but the "noise" was applied to their text layer: look-alike characters, lost separators, stripped accents, and at level 3 dropped or glued lines and a few digit swaps. The extractor was written against that same model, so its level 1-2 results are *expected* to be perfect.

| Measurement | Result (held-out; dev was the same within a few points) |
|---|---|
| Validator: each of 18 injected defect types is detected, and raises only its own code | 18 of 18 types detected, none mislabelled; 0 of 60 clean documents flagged. A baseline that only checks RUT digits and `net + IVA = total` catches 3 of 18 |
| Hostile XML (file XXE, HTTP XXE, billion laughs, external DTD, 5 MB document) | 5 of 5 refused before parsing; 3,000 random byte mutations of a valid file never raised |
| Field extraction, field accuracy at noise 0 / 1 / 2 / 3 | tolerant **1.000 / 1.000 / 1.000 / 0.894**; naive exact-pattern baseline **1.000 / 0.957 / 0.370 / 0.202** |
| Cross-check, PDF edited after the XML, noise 0-2 | all 6 edit kinds (total, net, coherent amounts, folio, issuer RUT, date) flagged **100%**; 0 of 60 untouched PDFs flagged |
| Cross-check at noise 3 | 100% flagged, **but 37 of 60 untouched PDFs are also flagged** (24 REVIEW, 13 MISMATCH) |
| Baseline: compare only the total | misses 45-73% of total edits at noise 2-3 because it answers OK when it cannot read |
| Baseline: judge the PDF by its own arithmetic | **0%** of an edit that changes net, IVA and total consistently (the cross-check catches 100%) |

### 2. Real OCR on degraded page images (new)

**Engine:** RapidOCR 1.4.4 (bundled ONNX models), CPU, offline, about 1.4 s per page. The PDF is rendered to an image, **damaged at image level by us** (Gaussian blur 1.4, noise sigma 22, 2 degrees of skew, 80 dpi, JPEG quality 15, and a combined "hard" mix), read, rebuilt into lines, and passed to the same tolerant extractor. **Template: this repository's single synthetic layout** (Helvetica 11 pt, black on white). Dev seeds 0-29 were used to build a small text adapter; held-out seeds 2000-2039 had never been rendered and ran **once** (lock: [`reports/ocr_heldout.lock`](reports/ocr_heldout.lock)). A first attempt at the held-out run died with no output (exit code 4, no lock, no report) before any number was seen; it was relaunched unchanged and the code hash matches (`70e02be71719d1c3`). Full tables: [`reports/ocr_dev.md`](reports/ocr_dev.md), [`reports/ocr_heldout.md`](reports/ocr_heldout.md).

Held-out, 40 documents per condition. "Before" is the **unchanged** extractor on raw OCR text; "adapter" restores spacing only (it cannot change a digit):

| Condition | Field accuracy: extractor as before | + OCR adapter | naive regexes | Untouched PDFs falsely flagged: before → adapter | Edited total · coherent edit flagged | Baseline: total-only compare catches edited total |
|---|---|---|---|---|---|---|
| clean | 0.936 | 1.000 | 0.275 | 20/40 → 0/40 | 40/40 · 40/40 | 26/40 |
| blur | 0.872 | 1.000 | 0.019 | 40/40 → 0/40 | 40/40 · 40/40 | 0/40 |
| noise | 0.930 | 1.000 | 0.058 | 22/40 → 0/40 | 40/40 · 40/40 | 1/40 |
| skew | 0.936 | 1.000 | 0.412 | 20/40 → 0/40 | 40/40 · 40/40 | 37/40 |
| lowdpi | 0.984 | 1.000 | 0.575 | 5/40 → 0/40 | 40/40 · 40/40 | 34/40 |
| jpeg | 0.847 | 0.971 | 0.003 | 40/40 → 9/40 | 40/40 · 40/40 | 0/40 |
| hard | 0.447 | 0.530 | 0.000 | 40/40 → 40/40 | 40/40 · 40/40 | 0/40 |

What it shows, and where the simulation was wrong:

- **The simulation was too optimistic about the extractor and too pessimistic about the engine.** The simulated noise never glued words, so the extractor had never met `FechaEmision:27deFebrerode2026`. On a *clean* page the unchanged extractor read every date wrong and falsely flagged 20 of 40 untouched PDFs; the simulation predicted 0. The adapter fixed that (dev and held-out agree to within a few points), but it was written after looking at dev output, so read its 1.000 as "this template, this engine".
- **Moderate image damage is harmless here** (blur, noise, skew, 80 dpi: 1.000 after the adapter, 0 untouched PDFs flagged), much better than the simulated level 3 (0.894 and 37 of 60 flagged). PP-OCR is robust to that kind of damage; the simulated digit swaps are not what it does.
- **JPEG quality 15 and the combined "hard" mix break it.** JPEG: issuer RUT right only 80% of the time, 9 of 40 untouched PDFs go to review. "Hard": field accuracy 0.530, and **all 40 untouched PDFs are flagged (39 as MISMATCH)**. "Edit caught: 100%" there is meaningless: everything is flagged, so a reviewer would be opening every document.
- **The cross-check still never missed an edit** (100% of edited totals and coherent edits flagged in all 7 conditions), and the baselines show why it matters: comparing only the total misses 35-100% of edited totals on real OCR text because it answers OK when it cannot read; the PDF-arithmetic baseline misses every coherent edit.

### 3. Signature layer against self-generated test keys (new)

Real XMLDSig and TED/CAF verification, run against a throwaway CA, signing certificate, "CAF authority" and per-issuer CAF keys generated in memory. Report: [`reports/crypto_eval.md`](reports/crypto_eval.md). Run with `python -m dtedoc eval-crypto`.

| Measurement | Result |
|---|---|
| Genuine signed documents verified (60 documents, RSA-SHA1 and RSA-SHA256) | 60/60 and 60/60; 0 falsely rejected; about 25 ms and 12 ms per document including signing |
| Attacks: 47 named attacks x 3 documents = 141 runs | **0 accepted**, every one rejected with the code it was meant to raise. Families: content 27, ted 18, key 18, cert 15, wrapping 24, uri 18, transform 12, algorithm 9 |
| What the attacks are | content edited after signing; digest recomputed but not re-signed; bit-flipped signatures; a CAF swapped, self-issued or issued to another RUT; an **insider with the signing certificate** who edits an amount and re-signs (only the TED's `FRMT` stops this); attacker CA, expired / not-yet-valid / non-signing / CA-flagged certificates, an expired trust anchor; **signature wrapping** (original hidden in `ds:Object`, a forged `Documento` reusing the signed ID, two `Documento`, a borrowed signature of another DTE, partial coverage); URI tricks (`""`, `#xpointer`, external http/file, wrong case, whitespace); forbidden transforms (XPath, XSLT, base64); a second `Reference`; MD5 and HMAC-key-confusion algorithms |
| Mutation analysis (each of 20 named defences switched off, 47 attacks re-run) | **14 defences are independently necessary** (attacks get through without them); **5 are covered by another layer** (`parser_agreement`, `namespace_check`, `signature_inside_documento`, `uri_syntax`, `unique_id`); **1 cannot be exercised** (`key_size`: the library refuses to generate keys under 1,024 bits). The tests pin both lists |
| Independent second opinion | `signxml` verifies what this code signs (RSA-SHA1 and SHA-256, three document types), and this code verifies what `signxml` signs (RSA-SHA256, exclusive c14n). The first version failed this check: lxml's c14n of a sub-element dropped inherited, unused namespace declarations; it is fixed |

## Findings worth keeping

- **Comparing two sources is stronger than checking one for consistency.** A forger who edits net, IVA and total together passes every arithmetic rule on the PDF; only the XML exposes it.
- **Unreadable has to be its own answer.** A baseline that answers OK when it cannot read looks harmless on clean documents and misses most edits once the text is damaged.
- **The tolerant extractor never repairs amounts with arithmetic**: that would cancel the evidence of tampering. Its only repair is the RUT check digit. The OCR adapter follows the same rule: it only restores spacing, and a property test (which caught a bug in my first version that dropped a zero) checks it never changes a digit.
- **Simulating the damage was not enough.** The first real OCR run exposed a failure mode (glued words) that the simulation, written by the same author as the extractor, could not contain.
- **An independent implementation caught a canonicalisation bug** in the signature code that every self-written test had passed. Self-made tests share the author's assumptions.
- **Signature checks are only as good as the binding between the verified element and the one you read.** Without "the signed element must be the `Documento` the validator parsed", three wrapping attacks are accepted even though every signature is genuine.
- **A fuzz test found a crash** (a corrupted encoding declaration raised `LookupError`). It is now a rejected file.

## Honest limits

- **All data is synthetic and generated by the same author as the validator, the extractor, the OCR adapter, the verifier and the attack corpus.** 18 of 18 defects and 0 of 141 attacks accepted mean the rules fire on problems I thought of, not that they cover real-world ones. No real DTE, RUT or company was used; random RUT bodies carry a valid check digit and could coincide with a real RUT by chance.
- **OCR was run on ONE synthetic template, with damage applied to the image by us.** Real scanners and phone cameras bring uneven lighting, stamps over text, shadows, perspective, multi-column layouts and other fonts that this does not imitate. The adapter was tuned on dev output of the same template that the held-out set uses, so dev ≈ held-out says little about another layout. The combined "hard" condition shows where it breaks.
- **No real SII CAF or certificate was used and none is bundled.** A pass is `..._VERIFIED_AGAINST_TEST_KEY`. The exact bytes the SII signs for the TED are modelled, not verified; revocation, CAF authorisation dates and the envelope-level signature are not checked; SHA-1 signatures are accepted because the SII's practice uses them. A document that passes here can still be rejected by the SII.
- **The attack corpus is mine.** An external reviewer would find attacks I did not think of; 14 necessary defences means these attacks need them, not that no others exist. Two parsers (defusedxml, then lxml) leave room for a parser differential I did not find (`docs/risk-matrix.md` R20).
- **No XSD validation, no SII lookups, no barcode.**
- **Held-out ≈ dev is weak evidence of generalisation** here, because both come from the same generators. Each held-out split was run once; `reports/heldout.lock` and `reports/ocr_heldout.lock` record the code hash that was evaluated.
- Duplicate detection is per batch (in memory), not against a database. Money is integer pesos.
- OCR is optional and heavy (about 150 MB). Untrusted images and PDFs reach OpenCV, ONNX Runtime and PyMuPDF: run it isolated for real inputs.

## Layout

```text
dtedoc/   rut.py, model.py, xmlio.py (read/write XML), validate.py, pdfgen.py, pdfread.py (tolerant + naive),
          noise.py (simulated), crosscheck.py, corpus.py, pipeline.py, evals.py, cli.py
          sig.py (XMLDSig + TED/CAF verification), testpki.py (test keys, in memory), sigattacks.py (47 attacks),
          sigeval.py, ocr.py (optional: render, degrade, OCR, adapter), evals_ocr.py (optional)
tests/    test_dtedoc.py (39), test_sig.py (24), test_ocr.py (15); 78 in all, 9 need the optional extras
data/sample/   a few XML and PDF files, reproducible with `python -m dtedoc generate`
reports/  eval_*.md/json, crypto_eval.*, ocr_dev.*, ocr_heldout.*, heldout.lock, ocr_heldout.lock
docs/     DECISIONS.md (27 decisions), CONFIGURATION.md, enterprise-qa.md, risk-matrix.md (R1-R25)
```

About 3,130 lines of package code and 750 of tests (`cat *.py | wc -l`, blank lines and comments included). See [AI-USAGE.md](AI-USAGE.md) for how the AI assistant was used.
