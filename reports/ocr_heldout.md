# OCR evaluation: ocr_heldout (document seeds 2000..2039)

Engine: rapidocr-onnxruntime 1.4.4, CPU, offline. REAL OCR on rendered page images; the degradations are applied by us to a perfect rendering. Template: one synthetic template (Helvetica 11 pt, black on white). Not evidence about real scans.

## 1. Field extraction (field accuracy; all fields right in brackets)

| Condition | OCR confidence | tolerant extractor, raw OCR text | tolerant extractor + OCR adapter | naive regexes |
|---|---|---|---|---|
| clean | 0.98 | 0.936 (0.50) | 1.000 (1.00) | 0.275 (0.00) |
| blur | 0.98 | 0.872 (0.00) | 1.000 (1.00) | 0.019 (0.00) |
| noise | 0.96 | 0.930 (0.45) | 1.000 (1.00) | 0.058 (0.00) |
| skew | 0.98 | 0.936 (0.50) | 1.000 (1.00) | 0.412 (0.00) |
| lowdpi | 0.97 | 0.984 (0.88) | 1.000 (1.00) | 0.575 (0.00) |
| jpeg | 0.97 | 0.847 (0.00) | 0.971 (0.78) | 0.003 (0.00) |
| hard | 0.94 | 0.447 (0.00) | 0.530 (0.00) | 0.000 (0.00) |

Per-field accuracy, tolerant extractor + adapter:

| Condition | tipo | folio | fecha | rut_emisor | rut_receptor | total | exento | neto | iva |
|---|---|---|---|---|---|---|---|---|---|
| clean | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| blur | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| noise | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| skew | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| lowdpi | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| jpeg | 1.00 | 1.00 | 0.97 | 0.80 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| hard | 1.00 | 0.20 | 0.95 | 0.47 | 1.00 | 0.05 | 0.43 | 0.06 | 0.42 |

## 2. PDF vs XML cross-check on OCR text

| Condition | untouched PDFs falsely flagged (raw / adapted) | edited total caught (raw / adapted) | coherent edit caught (raw / adapted) | edited total: baseline total-only | coherent edit: baseline PDF arithmetic |
|---|---|---|---|---|---|
| clean | 20/40 / 0/40 | 100% / 100% | 100% / 100% | 65% | 0% |
| blur | 40/40 / 0/40 | 100% / 100% | 100% / 100% | 0% | 0% |
| noise | 22/40 / 0/40 | 100% / 100% | 100% / 100% | 2% | 0% |
| skew | 20/40 / 0/40 | 100% / 100% | 100% / 100% | 92% | 0% |
| lowdpi | 5/40 / 0/40 | 100% / 100% | 100% / 100% | 85% | 0% |
| jpeg | 40/40 / 9/40 | 100% / 100% | 100% / 100% | 0% | 0% |
| hard | 40/40 / 40/40 | 100% / 100% | 100% / 100% | 0% | 100% |

Untouched-PDF breakdown with the adapter (OK / REVIEW / MISMATCH):

- clean: 40 / 0 / 0
- blur: 40 / 0 / 0
- noise: 40 / 0 / 0
- skew: 40 / 0 / 0
- lowdpi: 40 / 0 / 0
- jpeg: 31 / 9 / 0
- hard: 0 / 1 / 39

Engine calls not served from the cache in this run: 212 (1.43 s per page on this machine).

