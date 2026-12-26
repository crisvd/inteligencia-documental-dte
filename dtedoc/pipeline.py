"""One call from bytes to a verdict. Anything unsafe or malformed is a rejected file, never an exception."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from .model import Dte, Issue
from .sig import CRYPTO_CODES, NOT_SIG, NOT_TED, TrustConfig, verify_dtes
from .validate import validate
from .xmlio import XmlUnsafe, parse_xml


@dataclass
class DocResult:
    dte: Dte
    issues: list[Issue]

    @property
    def codes(self) -> set[str]:
        return {i.code for i in self.issues if i.severity != "info"}

    @property
    def verdict(self) -> str:
        return "REVIEW" if any(i.severity == "error" for i in self.issues) else "CONSISTENT"


@dataclass
class FileResult:
    status: str                      # checked | REJECTED_UNSAFE | REJECTED_MALFORMED
    detail: str = ""
    docs: list[DocResult] = field(default_factory=list)


_VERIFIED = ("SIGNATURE_VERIFIED_AGAINST_TEST_KEY", "TED_VERIFIED_AGAINST_TEST_KEY")


def check_xml(data: bytes, *, today: date, seen: set | None = None, trust: TrustConfig | None = None) -> FileResult:
    """With `trust=None` signatures are only noted (SIGNATURE_NOT_VERIFIED, TED_NOT_VERIFIED). With trust anchors the
    XMLDSig and the TED/CAF are really verified; the success codes say AGAINST_TEST_KEY because this repo only
    ships self-generated test anchors."""
    try:
        parsed = parse_xml(data)
    except XmlUnsafe as e:
        return FileResult("REJECTED_UNSAFE", str(e))
    except ValueError as e:
        return FileResult("REJECTED_MALFORMED", str(e))
    seen = set() if seen is None else seen
    docs = [DocResult(p.dte, p.issues + validate(p.dte, today=today, seen=seen)) for p in parsed]
    if trust is not None:
        crypto = verify_dtes(data, len(parsed), trust, today)
        for doc, extra in zip(docs, crypto):
            if extra:
                # a definitive crypto result replaces the "present but not verified" notes
                doc.issues = [i for i in doc.issues if i.code not in (NOT_SIG, NOT_TED)] + extra
    return FileResult("checked", docs=docs)
