"""Read the fields of a printed DTE from its PDF text layer: a tolerant extractor and a strict naive baseline.

Both return {field: value-or-None}. None means "could not read it": the caller must treat that as unknown, never as
zero. The tolerant extractor never uses arithmetic between fields to repair a value (that would hide tampering):
its only repair is the RUT check digit, which is independent of the amounts.
"""
from __future__ import annotations

import difflib
import re
import unicodedata
from datetime import date

import fitz  # PyMuPDF

from .model import COMPARE_FIELDS
from .pdfgen import MONTHS
from .rut import is_valid_rut

fitz.TOOLS.mupdf_display_errors(False)


def pdf_text(pdf: bytes) -> str:
    with fitz.open(stream=pdf, filetype="pdf") as doc:
        return "\n".join(page.get_text("text", sort=True) for page in doc)


def _strip_accents(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))


# ------------------------------------------------------------------ tolerant extractor

_TO_DIGIT = str.maketrans({"O": "0", "o": "0", "l": "1", "L": "1", "I": "1", "S": "5", "s": "5", "B": "8", "b": "8"})
_TO_LETTER = str.maketrans({"0": "O", "1": "I", "5": "S", "8": "B", "|": "I"})
_CONFUSABLE = {"0": "86", "1": "7", "3": "8", "5": "6", "6": "850", "7": "1", "8": "0365"}
_SPLIT_BEFORE = re.compile(r"(?<!\n)[ \t]*(?=(?:MONTO\s+NETO|MONTO\s+EXENTO|IVA\s*\(|TOTAL\b|R\.U\.T|SENOR|"
                           r"FECHA\s+EMISION|N\s*[°º]\s*\d|FACTURA|BOLETA|NOTA\s+DE|S\.I\.I|RUT\s*:|CANT\.|REF\.\s*:))", re.I)
_MONTHS = [m.upper() for m in MONTHS]


def _digits(s: str) -> str:
    return re.sub(r"\D", "", s.translate(_TO_DIGIT))


def _amount(rest: str) -> int | None:
    tail = rest.rsplit("$", 1)[-1] if "$" in rest else rest.rsplit(")", 1)[-1]
    d = _digits(tail)
    return int(d) if d else None


def _rut(rest: str) -> str | None:
    s = rest.translate(_TO_DIGIT).upper()
    chars = re.sub(r"[^0-9K]", "", s)
    if len(chars) < 7:
        return None
    body, dv = chars[:-1], chars[-1]
    cand = f"{body}-{dv}"
    if is_valid_rut(cand):
        return cand
    # one-character repair using look-alike digits; accepted only if exactly one candidate is a valid RUT
    found = set()
    for i, ch in enumerate(chars):
        for alt in _CONFUSABLE.get(ch, ""):
            t = chars[:i] + alt + chars[i + 1:]
            if is_valid_rut(f"{t[:-1]}-{t[-1]}"):
                found.add(f"{t[:-1]}-{t[-1]}")
    return found.pop() if len(found) == 1 else None


def _date(rest: str) -> str | None:
    m = re.search(r"(\S+)\s+DE\s+(\S+)\s+DE\s+(\S+)", rest.upper())
    if not m:
        return None
    day, mon, year = _digits(m.group(1)), m.group(2).translate(_TO_LETTER), _digits(m.group(3))
    close = difflib.get_close_matches(mon, _MONTHS, n=1, cutoff=0.6)
    if not (day and year and close):
        return None
    try:
        return date(int(year), _MONTHS.index(close[0]) + 1, int(day)).isoformat()
    except ValueError:
        return None


def _tipo(lab: str) -> int | None:
    if "NOTA" in lab and "CRED" in lab:
        return 61
    if "NOTA" in lab and "DEB" in lab:
        return 56
    if "BOLETA" in lab:
        return 39
    if "EXENTA" in lab or "NO AFECTA" in lab:
        return 34
    if "FACTURA" in lab:
        return 33
    return None


def extract_tolerant(text: str) -> dict:
    t = _strip_accents(text)
    t = _SPLIT_BEFORE.sub("\n", t)
    res: dict = {f: None for f in COMPARE_FIELDS}
    for raw in t.split("\n"):
        line = raw.strip()
        if not line:
            continue
        up = line.upper()
        lab = up.translate(_TO_LETTER)
        rest = line.split(":", 1)[1] if ":" in line else line
        if lab.startswith("REF"):
            continue
        if re.match(r"R\.?U\.?T\.", lab) and res["rut_emisor"] is None:
            res["rut_emisor"] = _rut(rest)
        elif re.match(r"RUT\b", lab) and res["rut_receptor"] is None:
            res["rut_receptor"] = _rut(rest)
        elif lab.startswith("FECHA") and res["fecha"] is None:
            res["fecha"] = _date(rest)
        elif re.match(r"N\s*[°º]", up) and res["folio"] is None:
            d = _digits(re.sub(r"^N\s*[°º]", "", up))
            res["folio"] = int(d) if d else None
        elif lab.startswith("MONTO") and "NETO" in lab and res["neto"] is None:
            res["neto"] = _amount(line)
        elif lab.startswith("MONTO") and "EXENTO" in lab and res["exento"] is None:
            res["exento"] = _amount(line)
        elif lab.startswith("IVA") and res["iva"] is None:
            res["iva"] = _amount(line)
        elif lab.startswith("TOTAL") and res["total"] is None:
            res["total"] = _amount(line)
        elif res["tipo"] is None and ("FACTURA" in lab or "BOLETA" in lab or "NOTA" in lab) and not lab.startswith("SENOR"):
            res["tipo"] = _tipo(lab)
    return res


# ------------------------------------------------------------------ naive baseline (exact patterns only)

_NAIVE_TITLES = {"FACTURA ELECTRÓNICA": 33, "FACTURA NO AFECTA O EXENTA ELECTRÓNICA": 34, "BOLETA ELECTRÓNICA": 39,
                 "NOTA DE DÉBITO ELECTRÓNICA": 56, "NOTA DE CRÉDITO ELECTRÓNICA": 61}
_AMT = r"(\d{1,3}(?:\.\d{3})*)"
_RUT_PAT = r"(\d{1,2}\.\d{3}\.\d{3}-[\dK])"
_NAIVE_MONTHS = {m: i + 1 for i, m in enumerate(MONTHS)}


def extract_naive(text: str) -> dict:
    """What a first attempt looks like: anchored regexes written against the clean layout, no normalisation."""
    def one(pat: str):
        m = re.search(pat, text, re.M)
        return m.group(1) if m else None

    res: dict = {f: None for f in COMPARE_FIELDS}
    for line in text.split("\n"):
        if line in _NAIVE_TITLES:
            res["tipo"] = _NAIVE_TITLES[line]
    f = one(r"^N° (\d+)$")
    res["folio"] = int(f) if f else None
    m = re.search(r"^Fecha Emisión: (\d{1,2}) de (\w+) de (\d{4})$", text, re.M)
    if m and m.group(2).lower() in _NAIVE_MONTHS:
        res["fecha"] = date(int(m.group(3)), _NAIVE_MONTHS[m.group(2).lower()], int(m.group(1))).isoformat()
    for key, pat in (("rut_emisor", rf"^R\.U\.T\.: {_RUT_PAT}$"), ("rut_receptor", rf"^RUT: {_RUT_PAT}$")):
        v = one(pat)
        res[key] = v.replace(".", "") if v else None
    for key, pat in (("neto", rf"^Monto Neto \$ {_AMT}$"), ("exento", rf"^Monto Exento \$ {_AMT}$"),
                     ("iva", rf"^IVA \(19%\) \$ {_AMT}$"), ("total", rf"^TOTAL \$ {_AMT}$")):
        v = one(pat)
        res[key] = int(v.replace(".", "")) if v else None
    return res
