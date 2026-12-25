"""Write and read DTE XML modelled on the public SII schema (EnvioDTE > SetDTE > DTE > Documento).

What is implemented: the element names and nesting of the real schema (IdDoc, Emisor, Receptor, Totales, Detalle,
Referencia, TED/DD/CAF, Signature), the SII namespace, ISO-8859-1 encoding, and a *structural* reading of it.
What is NOT implemented: XSD validation against the official files, XMLDSig verification, TED/CAF RSA verification,
and anything that talks to the SII. The signature and the CAF in generated files are random placeholders.
"""
from __future__ import annotations

import base64
import hashlib
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field

from defusedxml import DefusedXmlException
from defusedxml.ElementTree import ParseError, fromstring

from .model import Dte, Issue, Item, Ted

NS = "http://www.sii.cl/SiiDte"
DS = "http://www.w3.org/2000/09/xmldsig#"
MAX_BYTES = 5_000_000
ET.register_namespace("", NS)
ET.register_namespace("ds", DS)


class XmlUnsafe(Exception):
    """The document tried something a DTE never needs (DTD, entities, external references) or is too large."""


def _q(tag: str) -> str:
    return f"{{{NS}}}{tag}"


def _sub(parent: ET.Element, tag: str, text=None) -> ET.Element:
    e = ET.SubElement(parent, _q(tag))
    if text is not None:
        e.text = str(text)
    return e


def _ted_element(ted: Ted, rzn_receptor: str, first_item: str) -> ET.Element:
    t = ET.Element(_q("TED"), {"version": "1.0"})
    dd = _sub(t, "DD")
    for tag, v in (("RE", ted.re), ("TD", ted.td), ("F", ted.f), ("FE", ted.fe), ("RR", ted.rr),
                   ("RSR", rzn_receptor[:40]), ("MNT", ted.mnt), ("IT1", first_item[:40])):
        if v is not None:
            _sub(dd, tag, v)
    caf = _sub(dd, "CAF", None)
    caf.set("version", "1.0")
    da = _sub(caf, "DA")
    _sub(da, "RE", ted.re)
    _sub(da, "RS", "SYNTHETIC")
    _sub(da, "TD", ted.td)
    rng = _sub(da, "RNG")
    _sub(rng, "D", ted.caf_d)
    _sub(rng, "H", ted.caf_h)
    _sub(da, "FA", "2026-01-01")
    rsapk = _sub(da, "RSAPK")
    _sub(rsapk, "M", "PLACEHOLDER")
    _sub(rsapk, "E", "Aw==")
    _sub(da, "IDK", "100")
    _sub(caf, "FRMA", "PLACEHOLDER").set("algoritmo", "SHA1withRSA")
    _sub(dd, "TSTED", (ted.fe or "2026-01-01") + "T00:00:00")
    _sub(t, "FRMT", "PLACEHOLDER").set("algoritmo", "SHA1withRSA")
    return t


def _signature(seed: str) -> ET.Element:
    s = ET.Element(f"{{{DS}}}Signature")
    si = ET.SubElement(s, f"{{{DS}}}SignedInfo")
    ET.SubElement(si, f"{{{DS}}}CanonicalizationMethod", {"Algorithm": "http://www.w3.org/TR/2001/REC-xml-c14n-20010315"})
    ET.SubElement(si, f"{{{DS}}}SignatureMethod", {"Algorithm": "http://www.w3.org/2000/09/xmldsig#rsa-sha1"})
    ET.SubElement(s, f"{{{DS}}}SignatureValue").text = base64.b64encode(hashlib.sha256(seed.encode()).digest()).decode()
    return s


def build_dte(d: Dte) -> ET.Element:
    dte = ET.Element(_q("DTE"), {"version": "1.0"})
    doc = _sub(dte, "Documento")
    doc.set("ID", f"F{d.folio}T{d.tipo}")
    enc = _sub(doc, "Encabezado")
    idd = _sub(enc, "IdDoc")
    for tag, v in (("TipoDTE", d.tipo), ("Folio", d.folio), ("FchEmis", d.fecha)):
        if v is not None:
            _sub(idd, tag, v)
    em = _sub(enc, "Emisor")
    if d.rut_emisor is not None:
        _sub(em, "RUTEmisor", d.rut_emisor)
    _sub(em, "RznSoc", d.rzn_emisor or "")
    _sub(em, "GiroEmis", "SERVICIOS SINTETICOS")
    _sub(em, "Acteco", "620200")
    rc = _sub(enc, "Receptor")
    if d.rut_receptor is not None:
        _sub(rc, "RUTRecep", d.rut_receptor)
    _sub(rc, "RznSocRecep", d.rzn_receptor or "")
    tot = _sub(enc, "Totales")
    for tag, v in (("MntNeto", d.neto), ("MntExe", d.exento),
                   ("TasaIVA", None if d.tasa_iva is None else f"{d.tasa_iva}.00"), ("IVA", d.iva),
                   ("MntTotal", d.total)):
        if v is not None:
            _sub(tot, tag, v)
    for i, it in enumerate(d.items, 1):
        det = _sub(doc, "Detalle")
        _sub(det, "NroLinDet", i)
        if it.exento:
            _sub(det, "IndExe", 1)
        _sub(det, "NmbItem", it.nombre)
        _sub(det, "QtyItem", it.qty)
        _sub(det, "PrcItem", it.precio)
        _sub(det, "MontoItem", it.monto)
    for i, r in enumerate(d.referencias, 1):
        ref = _sub(doc, "Referencia")
        _sub(ref, "NroLinRef", i)
        for k in ("TpoDocRef", "FolioRef", "FchRef", "CodRef", "RazonRef"):
            if k in r:
                _sub(ref, k, r[k])
    if d.ted is not None:
        doc.append(_ted_element(d.ted, d.rzn_receptor or "", d.items[0].nombre if d.items else ""))
    _sub(doc, "TmstFirma", (d.fecha or "2026-01-01") + "T00:00:00")
    if d.has_signature:
        dte.append(_signature(f"{d.tipo}-{d.folio}"))
    return dte


def build_envio(dtes: list[Dte], *, rut_envia: str = "11111111-1") -> bytes:
    root = ET.Element(_q("EnvioDTE"), {"version": "1.0"})
    sd = _sub(root, "SetDTE", None)
    sd.set("ID", "SetDoc")
    car = _sub(sd, "Caratula")
    car.set("version", "1.0")
    _sub(car, "RutEmisor", dtes[0].rut_emisor if dtes else "")
    _sub(car, "RutEnvia", rut_envia)
    _sub(car, "RutReceptor", dtes[0].rut_receptor if dtes else "")
    _sub(car, "FchResol", "2026-01-01")
    _sub(car, "NroResol", "0")
    _sub(car, "TmstFirmaEnv", "2026-01-01T00:00:00")
    for d in dtes:
        sd.append(build_dte(d))
    return ET.tostring(root, encoding="ISO-8859-1", xml_declaration=True)


# ---------------------------------------------------------------- reading

@dataclass
class ParsedDoc:
    dte: Dte
    issues: list[Issue] = field(default_factory=list)  # structural problems found while reading


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _child(e: ET.Element | None, name: str) -> ET.Element | None:
    if e is None:
        return None
    for c in e:
        if _local(c.tag) == name:
            return c
    return None


def _text(e: ET.Element | None, name: str) -> str | None:
    c = _child(e, name)
    return None if c is None or c.text is None else c.text.strip()


def parse_xml(data: bytes | str) -> list[ParsedDoc]:
    """Read every DTE in an EnvioDTE (or a bare DTE). Raises XmlUnsafe for DTDs/entities/oversize input and
    ValueError for malformed XML; both are handled by the caller as a rejected file, never as a crash."""
    raw = data if isinstance(data, bytes) else data.encode("utf-8")
    if len(raw) > MAX_BYTES:
        raise XmlUnsafe(f"document larger than {MAX_BYTES} bytes")
    try:
        root = fromstring(raw, forbid_dtd=True, forbid_entities=True, forbid_external=True)
    except DefusedXmlException as e:
        raise XmlUnsafe(f"{type(e).__name__}: DTD/entity/external reference refused") from None
    except (ParseError, UnicodeDecodeError, LookupError, ValueError) as e:
        raise ValueError(f"malformed XML: {e}") from None
    dtes = [root] if _local(root.tag) == "DTE" else [e for e in root.iter() if _local(e.tag) == "DTE"]
    if not dtes:
        raise ValueError("no DTE element found")
    return [_read_dte(e) for e in dtes]


def _int(txt: str | None, name: str, issues: list[Issue]) -> int | None:
    if txt is None:
        return None
    try:
        return int(txt)
    except ValueError:
        issues.append(Issue("STRUCTURE_INVALID", "error", f"{name} is not an integer: {txt[:20]!r}"))
        return None


def _read_dte(dte_el: ET.Element) -> ParsedDoc:
    issues: list[Issue] = []
    doc = _child(dte_el, "Documento")
    if doc is None:
        return ParsedDoc(Dte(), [Issue("STRUCTURE_INVALID", "error", "missing Documento")])
    enc = _child(doc, "Encabezado")
    idd, em, rc, tot = (_child(enc, n) for n in ("IdDoc", "Emisor", "Receptor", "Totales"))
    required = [("Encabezado/IdDoc", idd), ("Encabezado/Emisor", em), ("Encabezado/Receptor", rc),
                ("Encabezado/Totales", tot)]
    for name, el in required:
        if el is None:
            issues.append(Issue("STRUCTURE_INVALID", "error", f"missing {name}"))
    for path, el, tag in (("IdDoc/TipoDTE", idd, "TipoDTE"), ("IdDoc/Folio", idd, "Folio"),
                          ("IdDoc/FchEmis", idd, "FchEmis"), ("Emisor/RUTEmisor", em, "RUTEmisor"),
                          ("Receptor/RUTRecep", rc, "RUTRecep"), ("Totales/MntTotal", tot, "MntTotal")):
        if el is not None and _child(el, tag) is None:
            issues.append(Issue("STRUCTURE_INVALID", "error", f"missing {path}"))
    items = []
    for det in (c for c in doc if _local(c.tag) == "Detalle"):
        nm, q, p, m = (_text(det, t) for t in ("NmbItem", "QtyItem", "PrcItem", "MontoItem"))
        items.append(Item(nm or "", _int(q, "QtyItem", issues) or 0, _int(p, "PrcItem", issues) or 0,
                          _int(m, "MontoItem", issues) or 0, _child(det, "IndExe") is not None))
    if not items:
        issues.append(Issue("STRUCTURE_INVALID", "error", "no Detalle lines"))
    refs = tuple({_local(c.tag): (c.text or "").strip() for c in r if _local(c.tag) != "NroLinRef"}
                 for r in doc if _local(r.tag) == "Referencia")
    ted = None
    ted_el = _child(doc, "TED")
    if ted_el is not None:
        dd = _child(ted_el, "DD")
        rng = _child(_child(_child(dd, "CAF"), "DA"), "RNG")
        ted = Ted(re=_text(dd, "RE"), td=_int(_text(dd, "TD"), "TED/TD", issues), f=_int(_text(dd, "F"), "TED/F", issues),
                  fe=_text(dd, "FE"), rr=_text(dd, "RR"), mnt=_int(_text(dd, "MNT"), "TED/MNT", issues),
                  caf_d=_int(_text(rng, "D"), "CAF/D", issues), caf_h=_int(_text(rng, "H"), "CAF/H", issues))
    has_sig = any(_local(c.tag) == "Signature" for c in dte_el)
    d = Dte(tipo=_int(_text(idd, "TipoDTE"), "TipoDTE", issues), folio=_int(_text(idd, "Folio"), "Folio", issues),
            fecha=_text(idd, "FchEmis"), rut_emisor=_text(em, "RUTEmisor"), rzn_emisor=_text(em, "RznSoc"),
            rut_receptor=_text(rc, "RUTRecep"), rzn_receptor=_text(rc, "RznSocRecep"),
            neto=_int(_text(tot, "MntNeto"), "MntNeto", issues), exento=_int(_text(tot, "MntExe"), "MntExe", issues),
            tasa_iva=_int((_text(tot, "TasaIVA") or "").split(".")[0] or None, "TasaIVA", issues), iva=_int(_text(tot, "IVA"), "IVA", issues),
            total=_int(_text(tot, "MntTotal"), "MntTotal", issues), items=tuple(items), referencias=refs, ted=ted,
            has_signature=has_sig)
    return ParsedDoc(d, issues)
