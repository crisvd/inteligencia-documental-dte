"""Data model. Amounts are integers (whole CLP): money never goes through floats."""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Optional

TIPOS = {33: "Factura Electrónica", 34: "Factura No Afecta o Exenta Electrónica", 39: "Boleta Electrónica",
         56: "Nota de Débito Electrónica", 61: "Nota de Crédito Electrónica"}
SUPPORTED_TIPOS = frozenset(TIPOS)
IVA_RATE_PERCENT = 19
GENERIC_BOLETA_RUT = "66666666-6"  # the SII's generic receiver for anonymous consumers


@dataclass(frozen=True)
class Item:
    nombre: str
    qty: int
    precio: int
    monto: int
    exento: bool = False


@dataclass(frozen=True)
class Ted:
    """The fields of the stamp (TED/DD) we can read. We never verify its RSA signature."""
    re: Optional[str] = None
    td: Optional[int] = None
    f: Optional[int] = None
    fe: Optional[str] = None
    rr: Optional[str] = None
    mnt: Optional[int] = None
    caf_d: Optional[int] = None
    caf_h: Optional[int] = None


@dataclass(frozen=True)
class Dte:
    tipo: Optional[int] = None
    folio: Optional[int] = None
    fecha: Optional[str] = None          # ISO yyyy-mm-dd as written in <FchEmis>
    rut_emisor: Optional[str] = None
    rzn_emisor: Optional[str] = None
    rut_receptor: Optional[str] = None
    rzn_receptor: Optional[str] = None
    neto: Optional[int] = None
    exento: Optional[int] = None
    tasa_iva: Optional[int] = None
    iva: Optional[int] = None
    total: Optional[int] = None
    items: tuple[Item, ...] = ()
    referencias: tuple[dict, ...] = ()
    ted: Optional[Ted] = None
    has_signature: bool = False

    def with_(self, **kw) -> "Dte":
        return replace(self, **kw)


@dataclass(frozen=True)
class Issue:
    code: str
    severity: str  # error | warning | info
    message: str


# The fields compared between the XML and the printed PDF, and extracted from the PDF.
COMPARE_FIELDS = ("tipo", "folio", "fecha", "rut_emisor", "rut_receptor", "neto", "exento", "iva", "total")


def truth_fields(d: Dte) -> dict:
    """What a printed document of this type shows, i.e. what extraction is scored on."""
    out = {"tipo": d.tipo, "folio": d.folio, "fecha": d.fecha, "rut_emisor": d.rut_emisor,
           "rut_receptor": d.rut_receptor, "total": d.total}
    if d.tipo == 34:
        out["exento"] = d.exento or 0
    else:
        out["neto"] = d.neto
        out["iva"] = d.iva
    return out


@dataclass
class PdfFields:
    values: dict = field(default_factory=dict)  # field -> value, absent/None = could not read
