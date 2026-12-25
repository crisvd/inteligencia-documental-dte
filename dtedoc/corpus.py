"""Synthetic corpus: clean DTEs, DTEs with one injected defect each, tampered PDFs and hostile XML.

Everything is generated from a seed. RUT bodies are random numbers with a correct check digit; they are not taken
from any real taxpayer, but a random RUT can coincide with a real one by chance. Names are invented.
"""
from __future__ import annotations

import random
from datetime import date, timedelta

from .model import GENERIC_BOLETA_RUT, Dte, Item, Ted
from .rut import check_digit, make_rut
from .validate import expected_iva
from .xmlio import build_envio

TODAY = date(2026, 6, 30)
CAF_RANGE = (1, 5000)
NAMES = ["Comercial Austral", "Servicios Andes", "Ingeniería Maipo", "Distribuidora Rapel", "Transportes Lican",
         "Consultora Huemul", "Imprenta Calafate", "Agrícola Cóndor", "Software Pehuén", "Construcciones Llaima",
         "Panadería Quillay", "Ferretería Copihue", "Logística Araucaria", "Estudio Ñandú", "Taller Mapocho"]
ITEMS = ["Servicio de consultoría", "Licencia de software", "Mantención mensual", "Flete nacional", "Insumos de oficina",
         "Soporte técnico", "Capacitación", "Arriendo de equipo", "Diseño gráfico", "Auditoría de seguridad"]
TIPO_MIX = (33, 33, 34, 39, 56, 61)


def _rut(rng: random.Random) -> str:
    return make_rut(rng.randint(76_000_000, 77_999_999))


def sync_ted(d: Dte) -> Dte:
    return d.with_(ted=Ted(re=d.rut_emisor, td=d.tipo, f=d.folio, fe=d.fecha, rr=d.rut_receptor, mnt=d.total,
                           caf_d=CAF_RANGE[0], caf_h=CAF_RANGE[1]))


def gen_clean(rng: random.Random, tipo: int = 33) -> Dte:
    n_items = rng.randint(1, 3)
    items = []
    for _ in range(n_items):
        qty, price = rng.randint(1, 5), rng.randint(10, 2000) * 100
        items.append(Item(rng.choice(ITEMS), qty, price, qty * price, exento=(tipo == 34)))
    base = sum(i.monto for i in items)
    fecha = (TODAY - timedelta(days=rng.randint(1, 200))).isoformat()
    receptor = GENERIC_BOLETA_RUT if tipo == 39 else _rut(rng)
    common = dict(tipo=tipo, folio=rng.randint(1, 4999), fecha=fecha, rut_emisor=_rut(rng), rzn_emisor=rng.choice(NAMES).upper(),
                  rut_receptor=receptor, rzn_receptor="CLIENTE FINAL" if tipo == 39 else rng.choice(NAMES).upper(),
                  items=tuple(items), has_signature=True)
    if tipo == 34:
        d = Dte(**common, exento=base, total=base)
    else:
        iva = expected_iva(base)
        d = Dte(**common, neto=base, tasa_iva=19, iva=iva, total=base + iva)
    if tipo in (56, 61):
        ref_date = (date.fromisoformat(fecha) - timedelta(days=rng.randint(1, 30))).isoformat()
        d = d.with_(referencias=({"TpoDocRef": "33", "FolioRef": str(rng.randint(1, 4999)), "FchRef": ref_date,
                                  "CodRef": "1", "RazonRef": "Corrige montos"},))
    return sync_ted(d)


def doc_for(seed: int) -> Dte:
    rng = random.Random(seed)
    return gen_clean(rng, TIPO_MIX[seed % len(TIPO_MIX)])


# ------------------------------------------------------------------ defects (one injected problem each)

def _recompute(d: Dte, neto: int) -> Dte:
    iva = expected_iva(neto)
    return d.with_(neto=neto, iva=iva, total=neto + iva)


def _d_rut_emisor(d, r):
    body, dv = d.rut_emisor.split("-")
    return d.with_(rut_emisor=f"{body}-{'0' if dv != '0' else '1'}")


def _d_rut_receptor(d, r):
    body, dv = d.rut_receptor.split("-")
    return d.with_(rut_receptor=f"{body}-{'0' if dv != '0' else '1'}")


def _d_iva(d, r):
    iva = d.iva + r.randint(100, 5000)
    return d.with_(iva=iva, total=d.neto + iva)


def _d_total(d, r):
    return d.with_(total=d.total + r.randint(1000, 50000))


def _d_detail_sum(d, r):
    return _recompute(d, d.neto + r.randint(1, 20) * 1000)


def _d_item_arith(d, r):
    it = d.items[0]
    return d.with_(items=(Item(it.nombre, it.qty, it.precio + 1000, it.monto, it.exento),) + d.items[1:])


def _d_future(d, r):
    return d.with_(fecha=(TODAY + timedelta(days=r.randint(1, 90))).isoformat())


def _d_invalid_date(d, r):
    return d.with_(fecha=r.choice(["2026-02-30", "2026-04-31", "2026-06-31", "2026-13-01"]))


def _d_too_old(d, r):
    return d.with_(fecha=(TODAY - timedelta(days=r.randint(400, 900))).isoformat())


def _d_unsupported(d, r):
    return d.with_(tipo=52)


def _d_no_ref(d, r):
    return d.with_(referencias=())


def _d_iva_exempt(d, r):
    return d.with_(iva=r.randint(1, 50) * 100)


def _d_no_sig(d, r):
    return d.with_(has_signature=False)


def _d_structure(d, r):
    return d.with_(rut_receptor=None)


def _d_folio_range(d, r):
    return d.with_(folio=CAF_RANGE[1] + r.randint(1, 500))


def _ted_mismatch(d: Dte, r) -> Dte:
    d = sync_ted(d)
    t = d.ted
    return d.with_(ted=Ted(t.re, t.td, t.f, t.fe, t.rr, (t.mnt or 0) + r.randint(1, 9) * 1000, t.caf_d, t.caf_h))


def _ted_missing(d, r):
    return d.with_(ted=None)


# name -> (base tipo, mutate, expected code, resync TED afterwards?)
DEFECTS: dict[str, tuple[int, callable, str, bool]] = {
    "RUT_EMISOR_INVALID": (33, _d_rut_emisor, "RUT_EMISOR_INVALID", True),
    "RUT_RECEPTOR_INVALID": (33, _d_rut_receptor, "RUT_RECEPTOR_INVALID", True),
    "IVA_MISMATCH": (33, _d_iva, "IVA_MISMATCH", True),
    "TOTAL_MISMATCH": (33, _d_total, "TOTAL_MISMATCH", True),
    "DETAIL_SUM_MISMATCH": (33, _d_detail_sum, "DETAIL_SUM_MISMATCH", True),
    "ITEM_ARITHMETIC": (33, _d_item_arith, "ITEM_ARITHMETIC", True),
    "DATE_FUTURE": (33, _d_future, "DATE_FUTURE", True),
    "DATE_INVALID": (33, _d_invalid_date, "DATE_INVALID", True),
    "DATE_TOO_OLD": (33, _d_too_old, "DATE_TOO_OLD", True),
    "UNSUPPORTED_TIPO": (33, _d_unsupported, "UNSUPPORTED_TIPO", True),
    "REFERENCIA_MISSING": (61, _d_no_ref, "REFERENCIA_MISSING", True),
    "IVA_ON_EXEMPT": (34, _d_iva_exempt, "IVA_ON_EXEMPT", True),
    "SIGNATURE_MISSING": (33, _d_no_sig, "SIGNATURE_MISSING", True),
    "STRUCTURE_INVALID": (33, _d_structure, "STRUCTURE_INVALID", True),
    "FOLIO_OUT_OF_RANGE": (33, _d_folio_range, "FOLIO_OUT_OF_RANGE", True),
    "TED_MISMATCH": (33, _ted_mismatch, "TED_MISMATCH", False),
    "TED_MISSING": (33, _ted_missing, "TED_MISSING", False),
}


def defective(seed: int, name: str) -> tuple[Dte, str]:
    tipo, fn, code, resync = DEFECTS[name]
    rng = random.Random(seed)
    d = fn(gen_clean(rng, tipo), rng)
    return (sync_ted(d) if resync else d), code


def duplicate_batch(seed: int) -> bytes:
    """Two documents with the same issuer, type and folio in one envelope (the second must be flagged)."""
    rng = random.Random(seed)
    a = gen_clean(rng, 33)
    b = gen_clean(rng, 33).with_(rut_emisor=a.rut_emisor, rzn_emisor=a.rzn_emisor, folio=a.folio)
    return build_envio([a, sync_ted(b)])


# ------------------------------------------------------------------ hostile XML (must be refused, never parsed)

def hostile_payloads() -> dict[str, bytes]:
    ok = build_envio([doc_for(1)]).decode("iso-8859-1")
    body = ok.split("?>", 1)[1]
    return {
        "xxe_file": ('<?xml version="1.0" encoding="ISO-8859-1"?><!DOCTYPE r [<!ENTITY x SYSTEM "file:///etc/passwd">]>'
                     '<EnvioDTE><SetDTE><DTE><Documento><Encabezado><IdDoc><TipoDTE>&x;</TipoDTE></IdDoc>'
                     '</Encabezado></Documento></DTE></SetDTE></EnvioDTE>').encode(),
        "xxe_http": ('<?xml version="1.0"?><!DOCTYPE r [<!ENTITY x SYSTEM "http://127.0.0.1:9/leak">]>'
                     '<EnvioDTE>&x;</EnvioDTE>').encode(),
        "billion_laughs": ('<?xml version="1.0"?><!DOCTYPE l [<!ENTITY a "aaaaaaaaaa"><!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;">'
                           '<!ENTITY c "&b;&b;&b;&b;&b;&b;&b;&b;"><!ENTITY d "&c;&c;&c;&c;&c;&c;&c;&c;">]><EnvioDTE>&d;</EnvioDTE>').encode(),
        "dtd_only": ('<?xml version="1.0"?><!DOCTYPE EnvioDTE SYSTEM "http://127.0.0.1:9/EnvioDTE_v10.dtd">' + body).encode(),
        "oversize": b"<EnvioDTE>" + b"A" * 5_100_000 + b"</EnvioDTE>",
    }


def sample_xml_files() -> dict[str, bytes]:
    """The small committed sample set."""
    bad, _ = defective(3, "TOTAL_MISMATCH")
    bad_rut, _ = defective(4, "RUT_EMISOR_INVALID")
    return {
        "factura_33_ok.xml": build_envio([doc_for(0)]),
        "factura_33_total_mismatch.xml": build_envio([bad]),
        "factura_33_rut_invalido.xml": build_envio([bad_rut]),
        "factura_33_folio_duplicado.xml": duplicate_batch(5),
        "ataque_xxe.xml": hostile_payloads()["xxe_file"],
    }


def tamper_pdf_sample() -> bytes:
    """The PDF of sample 0 with the total edited after the fact (the XML keeps the true amount)."""
    from .pdfgen import render_pdf
    d = doc_for(0)
    return render_pdf(d.with_(total=d.total + 250_000))
