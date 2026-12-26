# Risk matrix

Likelihood / impact are my judgement for using this design on real documents. "Status" says what the repository does about it.

| ID | Risk | L | I | Mitigation in this repo | Status |
|---|---|---|---|---|---|
| R1 | **"CONSISTENT" is read as "valid at the SII"** | H | H | Printed on every run; README table of what is not verified; verdict named CONSISTENT, not VALID | Mitigated by wording only |
| R2 | **Signature, TED and CAF are not verified against the real SII**, so a forged but self-consistent XML passes | H | H | By default `SIGNATURE_NOT_VERIFIED` is always reported. With trust anchors the verification is real (R17-R20) but only test anchors exist | Partly mitigated: the logic works, the real trust chain is missing |
| R3 | **XXE / entity expansion / external DTD** through an uploaded XML | M | H | `defusedxml` with DTD, entities, external refs forbidden; size cap; tests with real payloads and 3,000 mutations | Mitigated |
| R4 | **Deeply nested XML** exhausts memory or stack | L | M | 5 MB size cap only | Open: no depth limit |
| R5 | **Real scans are worse than the simulated noise** | H | H | Real OCR now runs on image damage and is reported beside the simulated numbers; unreadable becomes REVIEW | Partly mitigated: one synthetic template, damage applied by us; real scans still untested |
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
| R17 | **A pass against test keys is read as "authentic"** | H | H | Success codes say `AGAINST_TEST_KEY`; README and every `--trust` run print that the SII is not involved | Mitigated by wording only |
| R18 | **Signature wrapping or a reference trick the corpus did not think of** | M | H | 47 attacks in 8 families, structure checked first, the signed element must be the one validated, 20 named defences mutation-tested | Open: the corpus was written by the verifier's author; an external review would help |
| R19 | **Certificate revocation, CAF authorisation dates and the envelope-level `SetDTE` signature are not checked** | H | M | Documented; certificate validity dates are checked | Open |
| R20 | **Parser differential between the two parsers** | L | H | Same selection rule, same count required, comments and PIs dropped, entities never expanded | Open: see the mutation table, `parser_agreement` and `namespace_check` are not independently exercised |
| R21 | **SHA-1 signatures are accepted** (SII practice) | M | M | Message flags it; SHA-256 also accepted; MD5 and HMAC refused | Accepted |
| R22 | **OCR numbers are read as a forecast on real scans** | H | H | One synthetic template; damage applied to the image by us; the combined "hard" condition collapses; held-out run once | Documented |
| R23 | **OCR adapter tuned on dev flatters the dev numbers** | M | M | Dev and held-out reported separately; adapter cannot change a digit (property test); raw extractor reported beside it | Documented |
| R24 | **Large optional dependency (OpenCV, onnxruntime) and untrusted images** | M | M | Optional extra; no network; run isolated for real inputs | Open for real use |
| R25 | **The new core dependencies (`lxml`, `cryptography`) widen the attack surface** | L | H | Untrusted bytes reach lxml only after the defusedxml gate, with entity resolution and network off | Accepted; keep them updated |
