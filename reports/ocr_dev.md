# OCR evaluation: ocr_dev (document seeds 0..29)

Engine: rapidocr-onnxruntime 1.4.4, CPU, offline. REAL OCR on rendered page images; the degradations are applied by us to a perfect rendering. Template: one synthetic template (Helvetica 11 pt, black on white). Not evidence about real scans.

## 1. Field extraction (field accuracy; all fields right in brackets)

| Condition | OCR confidence | tolerant extractor, raw OCR text | tolerant extractor + OCR adapter | naive regexes |
|---|---|---|---|---|
| clean | 0.98 | 0.945 (0.57) | 1.000 (1.00) | 0.272 (0.00) |
| blur | 0.98 | 0.872 (0.00) | 1.000 (1.00) | 0.021 (0.00) |
| noise | 0.96 | 0.957 (0.67) | 1.000 (1.00) | 0.038 (0.00) |
| skew | 0.98 | 0.940 (0.53) | 1.000 (1.00) | 0.417 (0.00) |
| lowdpi | 0.97 | 0.975 (0.80) | 1.000 (1.00) | 0.583 (0.00) |
| jpeg | 0.97 | 0.855 (0.00) | 0.983 (0.87) | 0.000 (0.00) |
| hard | 0.94 | 0.438 (0.00) | 0.506 (0.00) | 0.000 (0.00) |

Per-field accuracy, tolerant extractor + adapter:

| Condition | tipo | folio | fecha | rut_emisor | rut_receptor | total | neto | iva | exento |
|---|---|---|---|---|---|---|---|---|---|
| clean | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| blur | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| noise | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| skew | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| lowdpi | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| jpeg | 1.00 | 1.00 | 1.00 | 0.87 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| hard | 1.00 | 0.10 | 0.93 | 0.37 | 1.00 | 0.10 | 0.16 | 0.40 | 0.00 |

## 2. PDF vs XML cross-check on OCR text

| Condition | untouched PDFs falsely flagged (raw / adapted) | edited total caught (raw / adapted) | coherent edit caught (raw / adapted) | edited total: baseline total-only | coherent edit: baseline PDF arithmetic |
|---|---|---|---|---|---|
| clean | 13/30 / 0/30 | 100% / 100% | 100% / 100% | 43% | 0% |
| blur | 30/30 / 0/30 | 100% / 100% | 100% / 100% | 0% | 0% |
| noise | 10/30 / 0/30 | 100% / 100% | 100% / 100% | 0% | 0% |
| skew | 14/30 / 0/30 | 100% / 100% | 100% / 100% | 90% | 0% |
| lowdpi | 6/30 / 0/30 | 100% / 100% | 100% / 100% | 97% | 0% |
| jpeg | 30/30 / 4/30 | 100% / 100% | 100% / 100% | 0% | 0% |
| hard | 30/30 / 30/30 | 100% / 100% | 100% / 100% | 0% | 100% |

Untouched-PDF breakdown with the adapter (OK / REVIEW / MISMATCH):

- clean: 30 / 0 / 0
- blur: 30 / 0 / 0
- noise: 30 / 0 / 0
- skew: 30 / 0 / 0
- lowdpi: 30 / 0 / 0
- jpeg: 26 / 4 / 0
- hard: 0 / 0 / 30

Engine calls not served from the cache in this run: 0.

