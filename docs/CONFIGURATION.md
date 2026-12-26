# Configuration and limits

There is no settings file; these are the knobs in code and on the command line.

| What | Where | Value | Effect |
|---|---|---|---|
| "Today" for date checks | `--today YYYY-MM-DD` (default: the real date for `validate`/`crosscheck`; fixed 2026-06-30 in the corpus and evals) | | Controls `DATE_FUTURE` / `DATE_TOO_OLD`. Evals fix it so they are reproducible |
| IVA rate and tolerance | `model.IVA_RATE_PERCENT`, `validate.IVA_TOLERANCE_CLP` | 19 %, ±1 peso | Larger tolerance hides small tampering; zero flags legitimate rounding |
| Maximum age | `validate.MAX_AGE_DAYS` | 365 | Older documents are a warning, not an error |
| Maximum XML size | `xmlio.MAX_BYTES` | 5,000,000 | Larger input is refused as unsafe before parsing |
| Supported types | `model.SUPPORTED_TIPOS` | 33, 34, 39, 56, 61 | Others raise `UNSUPPORTED_TIPO` (warning) |
| CAF folio range in generated data | `corpus.CAF_RANGE` | 1-5000 | Synthetic only; real ranges come from the CAF file |
| Noise levels | `noise.LEVELS` | 0-3 | See `noise.py`; simulated, not OCR |
| Held-out lock | `reports/heldout.lock` | | Delete it only if you accept that the held-out split becomes a dev set |
| Trust anchors | `validate --trust FOLDER` | `ca.pem` + `caf_authority.pem` | Without it signatures are only noted. With it they are verified against those anchors. `sign-demo` makes test anchors |
| Accepted signature algorithms | `sig.SIG_HASH`, `sig.DIGEST_HASH` | RSA-SHA1, RSA-SHA256; SHA-1, SHA-256 digests | Anything else is `SIGNATURE_STRUCTURE_REJECTED` |
| Accepted canonicalisation and transforms | `sig.ALLOWED_C14N`, `ALLOWED_TRANSFORMS` | c14n 1.0, exclusive c14n; enveloped-signature | Any other transform (XPath, XSLT, base64) is rejected, not applied |
| Minimum RSA key size | `sig.MIN_RSA_BITS` | 1,024 | Real CAF keys are 1,024 bits; certificates should be 2,048 |
| Certificate time check | `today` passed to the verifier | noon UTC of that date | A certificate expired on that date or not yet valid is `SIGNATURE_CERT_INVALID` |
| OCR conditions | `evals_ocr.CONDITIONS` | clean, blur 1.4, noise 22, skew 2 deg, 80 dpi, JPEG q15, combined | Applied to the image, not the text |
| OCR render resolution | `ocr render_image(dpi)` / `ocr --dpi` | 150 | Lower is faster and less accurate |
| OCR cache | `work/ocr_cache/` | keyed by image + engine version | Delete to force the engine to run again |
| OCR held-out lock | `reports/ocr_heldout.lock` | | Same rule as the simulated held-out lock |

## Verdicts

- `validate`: `CONSISTENT` (no error-level issue) or `REVIEW`. Warnings and the info codes (`SIGNATURE_NOT_VERIFIED`, `TED_NOT_VERIFIED`, `SIGNATURE_VERIFIED_AGAINST_TEST_KEY`, `TED_VERIFIED_AGAINST_TEST_KEY`) do not change the verdict. Exit code 0 / 1 (any REVIEW) / 2 (a file was rejected).
- `crosscheck`: `OK`, `MISMATCH` (a field was read and differs) or `REVIEW` (nothing differs but something could not be read). Exit code 0 / 1.

## What the XML reader checks by hand (not an XSD)

Required: `Documento`, `Encabezado/{IdDoc,Emisor,Receptor,Totales}`, `IdDoc/{TipoDTE,Folio,FchEmis}`, `Emisor/RUTEmisor`, `Receptor/RUTRecep`, `Totales/MntTotal`, at least one `Detalle`. Numeric elements must be integers (`TasaIVA` may be `19.00`). A missing or malformed required element is `STRUCTURE_INVALID`. Nothing else in the real schema is enforced (element order, lengths, enumerations, optional blocks such as `Transporte` or `OtraMoneda` are ignored).

## Signature codes

| Code | Severity | Meaning |
|---|---|---|
| `SIGNATURE_NOT_VERIFIED`, `TED_NOT_VERIFIED` | info | A signature/TED is present and nothing was checked (no trust anchors given) |
| `SIGNATURE_VERIFIED_AGAINST_TEST_KEY`, `TED_VERIFIED_AGAINST_TEST_KEY` | info | Verified against the anchors you supplied. Not a validation by the SII |
| `SIGNATURE_INVALID` | error | The digest of the Documento or the RSA signature over `SignedInfo` does not verify: the content or the signature was altered |
| `SIGNATURE_UNTRUSTED` | error | The certificate does not chain to a supplied anchor, is missing, or the `KeyValue` disagrees with it |
| `SIGNATURE_CERT_INVALID` | error | Expired, not yet valid, not allowed to sign, a CA certificate used as a leaf, or a too-short key |
| `SIGNATURE_STRUCTURE_REJECTED` | error | Wrapping, extra or misplaced signature, bad `Reference` URI, forbidden transform or algorithm, parsers disagree |
| `TED_SIGNATURE_INVALID` | error | `FRMT` does not verify with the CAF key: the stamp was altered or forged |
| `CAF_SIGNATURE_INVALID` | error | `FRMA` is not signed by a supplied CAF authority |
| `CAF_MISMATCH` | error | The CAF belongs to another RUT or document type than the TED states, or its key is unusable |

Commands: `validate --trust FOLDER`, `sign-demo --out DIR` (writes signed files and public anchors only), `eval-crypto [--gate]`, `ocr PDF [--show-text]`, `eval-ocr [--gate]`, `eval-ocr-heldout`.

## Dependencies

Core (`requirements.txt`): `reportlab` (generate the synthetic PDFs), `pymupdf` (read the text layer, render pages), `defusedxml` (safe parsing), `cryptography` (RSA, X.509), `lxml` (canonicalisation). Optional: `requirements-ocr.txt` (`rapidocr-onnxruntime`, `pillow`; about 150 MB with OpenCV and onnxruntime) and `requirements-interop.txt` (`signxml`, used only by two tests as an independent second opinion). No network, no model at runtime. CI runs Python 3.12 in two jobs: `test` (core) and `extras` (OCR and interop, with a check that nothing is skipped).
