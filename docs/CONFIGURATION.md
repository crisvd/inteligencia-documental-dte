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

## Verdicts

- `validate`: `CONSISTENT` (no error-level issue) or `REVIEW`. Warnings and the info `SIGNATURE_NOT_VERIFIED` do not change the verdict. Exit code 0 / 1 (any REVIEW) / 2 (a file was rejected).
- `crosscheck`: `OK`, `MISMATCH` (a field was read and differs) or `REVIEW` (nothing differs but something could not be read). Exit code 0 / 1.

## What the XML reader checks by hand (not an XSD)

Required: `Documento`, `Encabezado/{IdDoc,Emisor,Receptor,Totales}`, `IdDoc/{TipoDTE,Folio,FchEmis}`, `Emisor/RUTEmisor`, `Receptor/RUTRecep`, `Totales/MntTotal`, at least one `Detalle`. Numeric elements must be integers (`TasaIVA` may be `19.00`). A missing or malformed required element is `STRUCTURE_INVALID`. Nothing else in the real schema is enforced (element order, lengths, enumerations, optional blocks such as `Transporte` or `OtraMoneda` are ignored).

## Dependencies

`reportlab` (generate the synthetic PDFs), `pymupdf` (read the text layer), `defusedxml` (safe parsing). No OCR engine, no network, no model. Python 3.10+ should work; CI runs 3.12.
