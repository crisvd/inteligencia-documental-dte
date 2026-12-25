# Risk matrix

Likelihood / impact are my judgement for using this design on real documents. "Status" says what the repository does about it.

| ID | Risk | L | I | Mitigation in this repo | Status |
|---|---|---|---|---|---|
| R1 | **"CONSISTENT" is read as "valid at the SII"** | H | H | Printed on every run; README table of what is not verified; verdict named CONSISTENT, not VALID | Mitigated by wording only |
| R2 | **Signature, TED and CAF are not verified**, so a forged but self-consistent XML passes | H | H | `SIGNATURE_NOT_VERIFIED` always reported | Open: needs the SII's certificates |
| R3 | **XXE / entity expansion / external DTD** through an uploaded XML | M | H | `defusedxml` with DTD, entities, external refs forbidden; size cap; tests with real payloads and 3,000 mutations | Mitigated |
| R4 | **Deeply nested XML** exhausts memory or stack | L | M | 5 MB size cap only | Open: no depth limit |
| R5 | **Real scans are worse than the simulated noise** | H | H | Noise labelled as simulated; unreadable becomes REVIEW | Open: OCR never run |
| R6 | **A different PDF layout silently reads wrong fields** | M | H | Label-anchored; returns "unreadable" when a label is missing; a missing RUT is not guessed | Documented; tested only on one template |
| R7 | **Repairing values with arithmetic hides tampering** | M | H | Extractor forbidden to do it; test asserts an edited total is read as edited | Mitigated |
| R8 | **Review fatigue**: at heavy damage most documents go to a person | M | M | Measured and published (37 of 60 untouched at noise 3) | Documented |
| R9 | **Self-made corpus and validator inflate the numbers** | H | M | Baselines, a once-only held-out split, README says both come from one generator | Documented |
| R10 | **Random synthetic RUTs coincide with a real taxpayer** | L | L | Stated in README; no real names | Documented |
| R11 | **Duplicate detection resets between runs** | M | M | Per-batch only; stated | Open: needs a store |
| R12 | **Personal and commercial data in real invoices** (RUT, names, amounts) is processed and may be logged | M | H | Synthetic data only; the tool stores nothing and prints codes and amounts, not full documents | Open for real use: retention, access and logging policy |
| R13 | **Tolerance ±1 peso hides small edits** | L | L | Documented; configurable in code | Accepted |
| R14 | **The held-out split gets reused** and stops being held-out | M | M | Lock file refuses a second run; hash of the evaluated code is recorded | Mitigated; deleting the lock defeats it |
| R15 | **Unsupported document types are auto-handled by mistake** | L | M | `UNSUPPORTED_TIPO` always sends to REVIEW | Mitigated |
| R16 | **PDF parser vulnerabilities** (PyMuPDF reads untrusted files) | M | H | Nothing beyond keeping the dependency current | Open: no sandboxing; run it isolated for real inputs |
