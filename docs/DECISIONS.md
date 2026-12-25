# Decisions

Each entry: what, why, what was not done, and what would change it. "Inferred" marks a motive reconstructed from the code rather than written down at the time.

**1. The XML is the record; the PDF is evidence.** The XML is what the SII receives and what carries the stamp; the PDF is a rendering anyone can produce. So the PDF is compared against the XML and never the other way round. *Not done:* trusting whichever source parses more cleanly. *Would change if:* the process had no XML (a paper invoice): then only extraction and arithmetic apply, and the tool says so.

**2. Compare two sources instead of validating one harder.** A forger who changes net, IVA and total consistently passes every arithmetic rule on the PDF (measured: 0% caught by "PDF arithmetic only", 100% by the cross-check). *Cost:* it needs both files. *Would change if:* only one source exists.

**3. "Unreadable" is a third answer, not a pass.** The cross-check returns OK / MISMATCH / REVIEW. A baseline that says OK when it cannot read the total missed 45-73% of total edits at noise 2-3. *Cost:* at noise 3 more than half of the *untouched* PDFs go to a person (37 of 60 held-out). *Would change if:* a human review costs more than a missed edit; that is a business threshold, not a technical one.

**4. The extractor never repairs amounts with arithmetic.** "Total should be net + IVA, so fix it" would silently erase the very signal that a PDF was edited. The only repair is the RUT check digit (independent of amounts), accepted only when exactly one single-character fix makes a valid RUT. *Would change if:* extraction and tamper detection were separate pipelines with separate evidence.

**5. Deterministic code, no model, in this layer.** The inputs are structured (XML) or have a fixed template (the PDF text layer). Regexes and arithmetic are exact, free and testable; a model would add cost and a way to be wrong about numbers. *Inferred:* the same stance as `facturas-chile`. *Would change if:* real, varied scans arrived; then OCR plus a model for layout would be justified, still followed by these checks.

**6. `defusedxml` with DTD, entities and external references forbidden, plus a size cap.** A DTE never needs a DTD, so refusing all of them is simpler and safer than trying to allow "safe" ones. Refusal happens before any element is read. Tested with a file-reading entity (asserting the file's content never appears), an HTTP entity, billion laughs, an external DTD, a 5 MB document, and 3,000 random byte mutations. *Found by that last test:* a corrupted encoding declaration raised `LookupError`; now it is a rejected file. *Not done:* a depth limit; see the risk matrix.

**7. Integer pesos and integer IVA arithmetic.** `19% half-up` as `(neto*19*2+100)//200`, ±1 peso tolerance. Floats drift on large amounts (tested with 10,000,000,000). *Would change if:* a currency with decimals appeared (UF, USD).

**8. Model the real element names, validate by hand, not by XSD.** Reading real-shaped XML makes the code transferable to real files. Embedding the official XSDs would be the better check but requires bundling files I cannot verify offline. *Cost:* required-element checks cover only what is coded. *Would change if:* the XSD files were available and licensed to ship.

**9. Signature, TED and CAF are structural only.** The tool checks that the TED agrees with the header and that the folio lies in the CAF range, and reports `SIGNATURE_NOT_VERIFIED` every time. Verifying RSA needs the SII's CAF authority keys. *Why report it every time:* so "CONSISTENT" can never be read as "authentic".

**10. Simulated noise, labelled as simulated, with a harsh level.** No OCR engine here, so noise is applied to the text layer. Level 3 includes dropped lines and digit swaps that *cannot* be repaired, so the extractor has an honest ceiling (0.894) instead of a perfect score. *Limit:* the extractor and the noise model were written together; perfect scores at levels 1-2 are expected, not a finding.

**11. Dev / held-out split, held-out run once, lock file.** Tuning happened on seeds 0-59; seeds 1000-1059 ran once. A second run is refused because running it again after looking turns it into a dev set. *Limit:* same generator, so it guards against over-tuning, not against a wrong generator.

**12. One injected defect per document, checked for *only* its code.** "Detected" is not enough: a validator that raises five codes for one defect is noisy. The eval requires the exact set. To keep defects isolated, mutated documents get their TED re-synchronised unless the defect *is* in the TED.

**13. A naive baseline for each measurement.** RUT + total only (validator), exact-pattern regexes (extraction), total-only compare and PDF-arithmetic-only (cross-check). Without them, "100%" has nothing to be compared with.

**14. Duplicate detection per batch, key = issuer + type + folio.** The same folio under another type is legitimate (a credit note may reuse a number range). *Limit:* the state is in memory; production needs a store. *Would change if:* documents arrive over days.

**15. Reports are generated and committed; the dev numbers are gated in CI.** The held-out report is not regenerated in CI (the lock would refuse); it is committed as produced.
