"""Evaluation of the signature layer: false rejections on genuine signed documents, the attack corpus, and the
mutation analysis (which defences are independently necessary against that corpus).

Deterministic in outcome (keys are random, verdicts are not). There is no held-out split: nothing is tuned on a
dataset here. The corpus was written by the same author as the verifier, so it measures coverage of the attacks I
thought of, not of attacks that exist.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

from . import sig
from .corpus import TODAY, doc_for
from .pipeline import check_xml
from .sigattacks import ATTACKS, SEEDS, new_ctx, run_attack
from .testpki import TestPki, build_signed
from .sig import RSA_SHA1, RSA_SHA256

REPORTS = Path(__file__).resolve().parent.parent / "reports"
LEGIT_SEEDS = range(0, 60)


def eval_legit() -> dict:
    pki = TestPki.create()
    out = {}
    for name, alg in (("rsa-sha1", RSA_SHA1), ("rsa-sha256", RSA_SHA256)):
        verified = false_reject = 0
        t = time.perf_counter()
        for s in LEGIT_SEEDS:
            xml = build_signed([doc_for(s)], pki, sig_alg=alg)
            r = check_xml(xml, today=TODAY, trust=pki.trust())
            codes = {i.code for i in r.docs[0].issues}
            ok = sig.OK_SIG in codes and sig.OK_TED in codes and r.docs[0].verdict == "CONSISTENT"
            verified += ok
            false_reject += not ok
        out[name] = dict(n=len(LEGIT_SEEDS), verified=verified, false_rejects=false_reject,
                         ms_per_document=round(1000 * (time.perf_counter() - t) / len(LEGIT_SEEDS), 1))
    return out


def eval_attacks() -> dict:
    fam: dict[str, dict] = {}
    detail: dict[str, dict] = {}
    for seed in SEEDS:
        ctx = new_ctx(seed)
        for a in ATTACKS:
            _, accepted, raised = run_attack(ctx, a)
            f = fam.setdefault(a.family, dict(runs=0, accepted=0, rejected_with_expected_code=0))
            f["runs"] += 1
            f["accepted"] += accepted
            f["rejected_with_expected_code"] += (not accepted) and raised
            d = detail.setdefault(a.name, dict(family=a.family, expect=sorted(a.expect), accepted=0, runs=0))
            d["runs"] += 1
            d["accepted"] += accepted
    return dict(documents=list(SEEDS), attacks=len(ATTACKS), families=fam, detail=detail)


def eval_mutation(seeds=SEEDS) -> dict:
    ctxs = [new_ctx(s) for s in seeds]
    out = {}
    for name in sig.DEFENCES:
        leaked: set[str] = set()
        with sig.disabled(name):
            for ctx in ctxs:
                for a in ATTACKS:
                    try:
                        _, accepted, _ = run_attack(ctx, a)
                    except Exception:  # a crash is not an acceptance
                        accepted = False
                    if accepted:
                        leaked.add(a.name)
        out[name] = sorted(leaked)
    return out


def run() -> dict:
    return dict(legit=eval_legit(), attacks=eval_attacks(), mutation=eval_mutation())


def to_markdown(r: dict) -> str:
    L = ["# Signature layer evaluation (TEST keys only)", "",
         "Verification logic is real; the trust anchors are self-generated test keys, so a pass means "
         "`..._VERIFIED_AGAINST_TEST_KEY` and says nothing about the real SII. The attack corpus was written by the "
         "author of the verifier.", "", "## 1. Genuine signed documents (false rejections)", "",
         "| Signature algorithm | documents | verified | falsely rejected | ms per document (sign + verify) |", "|---|---|---|---|---|"]
    for k, v in r["legit"].items():
        L.append(f"| {k} | {v['n']} | {v['verified']} | {v['false_rejects']} | {v['ms_per_document']} |")
    a = r["attacks"]
    L += ["", f"## 2. Attacks ({a['attacks']} named attacks x {len(a['documents'])} documents)", "",
          "| Family | runs | accepted | rejected with the expected code |", "|---|---|---|---|"]
    for k, v in a["families"].items():
        L.append(f"| {k} | {v['runs']} | {v['accepted']} | {v['rejected_with_expected_code']} |")
    L += ["", "## 3. Mutation analysis: switch one defence off, which attacks get through?", "",
          "A defence with attacks listed is independently necessary against this corpus. An empty list means the "
          "attacks it targets are also stopped by another layer (defence in depth), or that no attack could be built.",
          "", "| Defence switched off | attacks accepted without it |", "|---|---|"]
    for k, v in r["mutation"].items():
        L.append(f"| {k} | {', '.join(v) if v else '(none: layered or untestable)'} |")
    return "\n".join(L) + "\n"


def write(r: dict) -> None:
    REPORTS.mkdir(exist_ok=True)
    (REPORTS / "crypto_eval.json").write_text(json.dumps(r, indent=2) + "\n", encoding="utf-8")
    (REPORTS / "crypto_eval.md").write_text(to_markdown(r), encoding="utf-8")
