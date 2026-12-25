# How AI was used in this repository

This project was built in a pair-programming session with an AI assistant (Claude, Anthropic), working from the repository owner's goals; the commit history declares it with `Co-Authored-By` trailers.

**What the AI did:** proposed the design, modelled the DTE XML on the public SII element names, wrote the parser, the validator, the PDF generator and reader, the simulated noise, the cross-check, the synthetic corpus with injected defects and the evaluations, and interpreted the results.

**What the owner did:** chose the project and scope (XML vs PDF for Chilean DTE), the constraints (zero cost, offline, synthetic data only, public repository) and reviewed the results.

**What no model does in the code:** there is no model at runtime. Every check is deterministic code.

**How correctness is checked, independently of who wrote the code:** 39 unit tests (RUT digits, leap days, IVA rounding on large amounts, round trips for every document type, each injected defect raising exactly its own code, the PDF reader returning "unreadable" rather than a guess, a test that an edited total is read as edited); security tests with real XXE and entity-expansion payloads plus a mutation fuzz that already found one crash; evaluations against baselines; and a held-out split run once with a lock.

**What the AI could not check:** it has no real DTE, no OCR engine and no access to the SII, so real-format compliance, real scans and signature validity are unverified and stated as such. If you are evaluating this repository, read `docs/DECISIONS.md` and ask the owner why the extractor is forbidden to repair an amount with arithmetic, and why "could not read" is its own verdict.
