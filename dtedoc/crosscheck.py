"""Compare the XML (the legal record) with what the PDF shows (what a human reads and approves)."""
from __future__ import annotations

from dataclasses import dataclass, field

from .model import Dte, truth_fields
from .validate import expected_iva


@dataclass
class CrossResult:
    verdict: str                                  # OK | MISMATCH | REVIEW
    mismatched: list = field(default_factory=list)   # (field, xml value, pdf value)
    unreadable: list = field(default_factory=list)   # fields the PDF reader could not extract


def cross_check(xml: Dte, pdf_values: dict) -> CrossResult:
    """MISMATCH: a field was read and differs. REVIEW: nothing differs but something could not be read (unknown is
    never treated as a match). OK: every field the printed type shows was read and equals the XML."""
    mism, unread = [], []
    for name, want in truth_fields(xml).items():
        got = pdf_values.get(name)
        if got is None:
            unread.append(name)
        elif got != want:
            mism.append((name, want, got))
    verdict = "MISMATCH" if mism else "REVIEW" if unread else "OK"
    return CrossResult(verdict, mism, unread)


def naive_cross_check(xml: Dte, pdf_values: dict) -> str:
    """Baseline: compare only the total, and silently pass when it could not be read."""
    got = pdf_values.get("total")
    return "MISMATCH" if got is not None and got != xml.total else "OK"


def pdf_internal_consistent(values: dict) -> bool:
    """Baseline 2: judge the PDF by its own arithmetic only (no XML). A coherent edit passes."""
    n, i, t, e = values.get("neto"), values.get("iva"), values.get("total"), values.get("exento")
    if t is None:
        return False
    if n is not None and i is not None:
        return abs(i - expected_iva(n)) <= 1 and n + i == t
    if e is not None:
        return e == t
    return False
