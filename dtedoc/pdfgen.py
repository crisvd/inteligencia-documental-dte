"""Render a DTE as a printed-representation PDF (a text layer, one line per field), deterministically.

This is a *synthetic look-alike*: the real "representación impresa" also carries a PDF417 barcode with the TED
and the SII's legend; here the barcode is not drawn and nothing in the PDF is scannable.
"""
from __future__ import annotations

import io

from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from .model import Dte
from .rut import format_rut

MONTHS = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
          "noviembre", "diciembre"]
TITLES = {33: "FACTURA ELECTRÓNICA", 34: "FACTURA NO AFECTA O EXENTA ELECTRÓNICA", 39: "BOLETA ELECTRÓNICA",
          56: "NOTA DE DÉBITO ELECTRÓNICA", 61: "NOTA DE CRÉDITO ELECTRÓNICA", 52: "GUÍA DE DESPACHO ELECTRÓNICA"}


def clp(n: int) -> str:
    return f"{n:,}".replace(",", ".")


def long_date(iso: str) -> str:
    y, m, d = iso.split("-")
    return f"{int(d)} de {MONTHS[int(m) - 1].capitalize()} de {y}"


def lines_for(d: Dte) -> list[str]:
    out = [f"R.U.T.: {format_rut(d.rut_emisor)}", TITLES.get(d.tipo, "DOCUMENTO ELECTRÓNICO"), f"N° {d.folio}",
           "S.I.I. - SANTIAGO CENTRO", d.rzn_emisor or "", f"Fecha Emisión: {long_date(d.fecha)}",
           f"SEÑOR(ES): {d.rzn_receptor}", f"RUT: {format_rut(d.rut_receptor)}",
           "Cant. Descripción P. Unit. Valor"]
    for it in d.items:
        out.append(f"{it.qty} {it.nombre} {clp(it.precio)} {clp(it.monto)}")
    for r in d.referencias:
        out.append(f"Ref.: documento {r.get('TpoDocRef', '')} folio {r.get('FolioRef', '')} del {r.get('FchRef', '')}")
    if d.tipo == 34:
        out.append(f"Monto Exento $ {clp(d.exento or 0)}")
    else:
        out += [f"Monto Neto $ {clp(d.neto)}", f"IVA (19%) $ {clp(d.iva)}"]
    out.append(f"TOTAL $ {clp(d.total)}")
    return out


def render_pdf(d: Dte) -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4, invariant=1, pageCompression=0)
    y = 800
    for line in lines_for(d):
        c.setFont("Helvetica-Bold" if y > 770 else "Helvetica", 11)
        c.drawString(50, y, line)
        y -= 22
    c.showPage()
    c.save()
    return buf.getvalue()
