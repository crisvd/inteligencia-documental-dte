"""Deterministic structural/arithmetic validation of a parsed DTE. No AI, no network, no SII.

"Passes" here means *internally consistent*. It does NOT mean the SII accepted the document: that needs the
signature, the CAF and the SII's own state, none of which are verified here (see SIGNATURE_NOT_VERIFIED).
"""
from __future__ import annotations

from datetime import date, timedelta

from .model import IVA_RATE_PERCENT, SUPPORTED_TIPOS, Dte, Issue
from .rut import is_valid_rut, normalize_rut

IVA_TOLERANCE_CLP = 1
MAX_AGE_DAYS = 365


def expected_iva(neto: int) -> int:
    """19% of the net, half-up to whole pesos, in integer arithmetic."""
    return (neto * IVA_RATE_PERCENT * 2 + 100) // 200


def parse_iso(s: str | None) -> date | None:
    try:
        return date.fromisoformat(s) if s else None
    except ValueError:
        return None


def validate(d: Dte, *, today: date, seen: set | None = None) -> list[Issue]:
    """`seen` accumulates (issuer, type, folio) across a batch so duplicates are reported on the second sight."""
    out: list[Issue] = []
    add = lambda c, sev, m: out.append(Issue(c, sev, m))  # noqa: E731

    if d.tipo is not None and d.tipo not in SUPPORTED_TIPOS:
        add("UNSUPPORTED_TIPO", "warning", f"document type {d.tipo} is not handled automatically")

    if d.rut_emisor is not None and not is_valid_rut(d.rut_emisor):
        add("RUT_EMISOR_INVALID", "error", f"issuer RUT {d.rut_emisor} fails the check-digit test")
    if d.rut_receptor is not None and not is_valid_rut(d.rut_receptor):
        add("RUT_RECEPTOR_INVALID", "error", f"receiver RUT {d.rut_receptor} fails the check-digit test")
    _amounts(d, add)
    _items(d, add)
    _dates(d, today, add)

    if d.tipo in (56, 61) and not d.referencias:
        add("REFERENCIA_MISSING", "error", "a debit/credit note must reference the document it corrects")

    _ted(d, add)
    if not d.has_signature:
        add("SIGNATURE_MISSING", "error", "no ds:Signature element")
    else:
        add("SIGNATURE_NOT_VERIFIED", "info", "signature present but NOT cryptographically verified here")

    if seen is not None and d.rut_emisor and d.folio is not None and d.tipo is not None:
        key = (normalize_rut(d.rut_emisor), d.tipo, d.folio)
        if key in seen:
            add("DUPLICATE_FOLIO", "error", "same issuer, type and folio already seen in this batch")
        seen.add(key)
    return out


def _amounts(d: Dte, add) -> None:
    if d.total is None:
        return
    for name in ("neto", "exento", "iva", "total"):
        v = getattr(d, name)
        if v is not None and v < 0:
            add("NEGATIVE_AMOUNT", "error", f"{name} is negative")
    if d.tasa_iva is not None and d.tasa_iva != IVA_RATE_PERCENT and d.tipo != 34:
        add("TASA_UNEXPECTED", "warning", f"TasaIVA {d.tasa_iva} is not {IVA_RATE_PERCENT}")
    neto, exe, iva = d.neto or 0, d.exento or 0, d.iva or 0
    if d.tipo == 34:
        if iva:
            add("IVA_ON_EXEMPT", "error", "an exempt invoice must not charge IVA")
        if neto + exe != d.total:
            add("TOTAL_MISMATCH", "error", "exempt + net does not equal the total")
        return
    if d.neto is None or d.iva is None:
        add("STRUCTURE_INVALID", "error", "an affected document needs MntNeto and IVA")
        return
    if abs(iva - expected_iva(neto)) > IVA_TOLERANCE_CLP:
        add("IVA_MISMATCH", "error", f"IVA {iva} is not 19% of net {neto}")
    if neto + exe + iva != d.total:
        add("TOTAL_MISMATCH", "error", "net + exempt + IVA does not equal the total")


def _items(d: Dte, add) -> None:
    if not d.items or d.total is None:
        return
    taxed = sum(i.monto for i in d.items if not i.exento)
    exempt = sum(i.monto for i in d.items if i.exento)
    want_taxed = d.neto or 0
    want_exempt = d.exento or 0
    if d.tipo == 34:  # exempt documents: every line is exempt or net-free
        taxed, want_taxed = taxed + exempt, (d.neto or 0) + want_exempt
        exempt = want_exempt = 0
    if taxed != want_taxed or exempt != want_exempt:
        add("DETAIL_SUM_MISMATCH", "error", "the sum of the Detalle lines does not match the Totales")
    for i in d.items:
        if abs(i.qty * i.precio - i.monto) > 1:
            add("ITEM_ARITHMETIC", "error", f"{i.nombre!r}: qty x price != line amount")
            break


def _dates(d: Dte, today: date, add) -> None:
    if d.fecha is None:
        return
    dt = parse_iso(d.fecha)
    if dt is None:
        add("DATE_INVALID", "error", f"{d.fecha!r} is not a real calendar date")
    elif dt > today:
        add("DATE_FUTURE", "error", "issue date is in the future")
    elif dt < today - timedelta(days=MAX_AGE_DAYS):
        add("DATE_TOO_OLD", "warning", "issue date is more than a year old")


def _ted(d: Dte, add) -> None:
    t = d.ted
    if t is None:
        add("TED_MISSING", "error", "no TED stamp")
        return
    diffs = [n for n, a, b in (("RE", t.re, d.rut_emisor), ("TD", t.td, d.tipo), ("F", t.f, d.folio),
                               ("FE", t.fe, d.fecha), ("RR", t.rr, d.rut_receptor), ("MNT", t.mnt, d.total))
             if a != b]
    add("TED_NOT_VERIFIED", "info", "TED/CAF signatures present but NOT cryptographically verified here")
    if diffs:
        add("TED_MISMATCH", "error", f"TED fields differ from the header: {', '.join(diffs)}")
    if d.folio is not None and t.caf_d is not None and t.caf_h is not None and not t.caf_d <= d.folio <= t.caf_h:
        add("FOLIO_OUT_OF_RANGE", "error", f"folio {d.folio} is outside the CAF range {t.caf_d}-{t.caf_h}")


def errors(issues: list[Issue]) -> list[Issue]:
    return [i for i in issues if i.severity == "error"]
