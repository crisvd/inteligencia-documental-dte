"""One call from bytes to a verdict. Anything unsafe or malformed is a rejected file, never an exception."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from .model import Dte, Issue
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


def check_xml(data: bytes, *, today: date, seen: set | None = None) -> FileResult:
    try:
        parsed = parse_xml(data)
    except XmlUnsafe as e:
        return FileResult("REJECTED_UNSAFE", str(e))
    except ValueError as e:
        return FileResult("REJECTED_MALFORMED", str(e))
    seen = set() if seen is None else seen
    docs = [DocResult(p.dte, p.issues + validate(p.dte, today=today, seen=seen)) for p in parsed]
    return FileResult("checked", docs=docs)
