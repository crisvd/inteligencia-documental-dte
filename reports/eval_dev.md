# Evaluation: dev (document seeds 0..59)

Scan noise is SIMULATED on the PDF text layer (no OCR engine was run). See the README for what that means.

## 1. Validator

Clean documents flagged: 0 of 60.

| Injected defect | detected | only that code | baseline (RUT + total only) |
|---|---|---|---|
| RUT_EMISOR_INVALID | 5/5 | 5/5 | 5/5 |
| RUT_RECEPTOR_INVALID | 5/5 | 5/5 | 5/5 |
| IVA_MISMATCH | 5/5 | 5/5 | 0/5 |
| TOTAL_MISMATCH | 5/5 | 5/5 | 5/5 |
| DETAIL_SUM_MISMATCH | 5/5 | 5/5 | 0/5 |
| ITEM_ARITHMETIC | 5/5 | 5/5 | 0/5 |
| DATE_FUTURE | 5/5 | 5/5 | 0/5 |
| DATE_INVALID | 5/5 | 5/5 | 0/5 |
| DATE_TOO_OLD | 5/5 | 5/5 | 0/5 |
| UNSUPPORTED_TIPO | 5/5 | 5/5 | 0/5 |
| REFERENCIA_MISSING | 5/5 | 5/5 | 0/5 |
| IVA_ON_EXEMPT | 5/5 | 5/5 | 0/5 |
| SIGNATURE_MISSING | 5/5 | 5/5 | 0/5 |
| STRUCTURE_INVALID | 5/5 | 5/5 | 0/5 |
| FOLIO_OUT_OF_RANGE | 5/5 | 5/5 | 0/5 |
| TED_MISMATCH | 5/5 | 5/5 | 0/5 |
| TED_MISSING | 5/5 | 5/5 | 0/5 |
| DUPLICATE_FOLIO | 10/10 | 10/10 | 0/10 |

## 4. XML security: 5 of 5 hostile documents refused

| Payload | Result |
|---|---|
| xxe_file | REJECTED_UNSAFE |
| xxe_http | REJECTED_UNSAFE |
| billion_laughs | REJECTED_UNSAFE |
| dtd_only | REJECTED_UNSAFE |
| oversize | REJECTED_UNSAFE |

## 2. Field extraction from the PDF text (9 fields max per document)

| Noise level | tolerant: field accuracy | tolerant: all fields right | naive: field accuracy | naive: all fields right |
|---|---|---|---|---|
| 0 | 1.000 | 1.000 | 1.000 | 1.000 |
| 1 | 1.000 | 1.000 | 0.970 | 0.850 |
| 2 | 1.000 | 1.000 | 0.345 | 0.000 |
| 3 | 0.881 | 0.450 | 0.202 | 0.000 |

Per-field accuracy of the tolerant extractor:

| Noise level | tipo | folio | fecha | rut_emisor | rut_receptor | total | neto | iva | exento |
|---|---|---|---|---|---|---|---|---|---|
| 0 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| 1 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| 2 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| 3 | 0.93 | 0.85 | 0.95 | 0.87 | 0.82 | 0.82 | 0.92 | 0.88 | 1.00 |

## 3. PDF vs XML cross-check

### Noise level 0

Untouched PDFs (60): OK 60, REVIEW 0, MISMATCH 0 (baselines: total-only compare flags 0; PDF-arithmetic-only flags 0).

| PDF edit | flagged (MISMATCH or REVIEW) | MISMATCH | baseline: total-only compare | baseline: PDF arithmetic only |
|---|---|---|---|---|
| total | 100% | 100% | 100% | 100% |
| neto | 100% | 100% | 0% | 100% |
| coherent | 100% | 100% | 100% | 0% |
| folio | 100% | 100% | 0% | 0% |
| rut_emisor | 100% | 100% | 0% | 0% |
| fecha | 100% | 100% | 0% | 0% |

### Noise level 1

Untouched PDFs (60): OK 60, REVIEW 0, MISMATCH 0 (baselines: total-only compare flags 0; PDF-arithmetic-only flags 0).

| PDF edit | flagged (MISMATCH or REVIEW) | MISMATCH | baseline: total-only compare | baseline: PDF arithmetic only |
|---|---|---|---|---|
| total | 100% | 100% | 97% | 100% |
| neto | 100% | 100% | 0% | 100% |
| coherent | 100% | 100% | 97% | 0% |
| folio | 100% | 100% | 0% | 0% |
| rut_emisor | 100% | 100% | 0% | 0% |
| fecha | 100% | 100% | 0% | 0% |

### Noise level 2

Untouched PDFs (60): OK 60, REVIEW 0, MISMATCH 0 (baselines: total-only compare flags 0; PDF-arithmetic-only flags 0).

| PDF edit | flagged (MISMATCH or REVIEW) | MISMATCH | baseline: total-only compare | baseline: PDF arithmetic only |
|---|---|---|---|---|
| total | 100% | 100% | 47% | 100% |
| neto | 100% | 100% | 0% | 100% |
| coherent | 100% | 100% | 50% | 0% |
| folio | 100% | 100% | 0% | 0% |
| rut_emisor | 100% | 100% | 0% | 0% |
| fecha | 100% | 100% | 0% | 0% |

### Noise level 3

Untouched PDFs (60): OK 27, REVIEW 23, MISMATCH 10 (baselines: total-only compare flags 0; PDF-arithmetic-only flags 17).

| PDF edit | flagged (MISMATCH or REVIEW) | MISMATCH | baseline: total-only compare | baseline: PDF arithmetic only |
|---|---|---|---|---|
| total | 100% | 95% | 28% | 100% |
| neto | 100% | 95% | 0% | 100% |
| coherent | 100% | 100% | 33% | 28% |
| folio | 100% | 92% | 0% | 27% |
| rut_emisor | 100% | 92% | 0% | 25% |
| fecha | 100% | 98% | 0% | 33% |

