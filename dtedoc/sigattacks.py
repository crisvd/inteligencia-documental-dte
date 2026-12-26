"""A named corpus of attacks on signed DTEs, each built from a genuinely signed synthetic document.

The same corpus drives the unit tests, the mutation tests (switch one defence off, see which attacks get in) and
`python -m dtedoc eval-crypto`. It was written by the same author as the verifier, so it measures "the attacks I
thought of", not "attacks that exist" (see docs/risk-matrix.md).

Each attack returns the attacked bytes, the trust anchors to verify against, and the index of the DTE under test.
It is "accepted" when the crypto layer alone raises no crypto error for that DTE.
"""
from __future__ import annotations

import base64
import hashlib
from copy import deepcopy
from dataclasses import dataclass
from datetime import date
from typing import Callable

from lxml import etree

from .corpus import TODAY, doc_for
from .sig import (C14N, DS, NS, RSA_SHA1, RSA_SHA256, SHA1_URI, TrustConfig, _kids, _local, c14n, lxml_parse,
                  verify_dtes, CRYPTO_CODES, OK_SIG, OK_TED)
from .testpki import Signer, TestPki, _b64, _i2b, _utc, _sign, build_signed, make_ca, new_key, resign, sign_envelope
from .xmlio import build_envio


@dataclass
class Ctx:
    pki: TestPki
    victim: object          # the Dte that was signed
    signed: bytes           # a valid signed envelope holding that one DTE
    attacker_pki: TestPki


@dataclass(frozen=True)
class Attack:
    name: str
    family: str
    expect: frozenset       # at least one of these codes must be raised
    build: Callable         # Ctx -> (bytes, TrustConfig | None, index of the DTE under test)


# ------------------------------------------------------------------ helpers

def _root(xml: bytes):
    return lxml_parse(xml)


def _out(root) -> bytes:
    return etree.tostring(root, encoding="ISO-8859-1", xml_declaration=True)


def _dtes(root) -> list:
    return [e for e in root.iter() if isinstance(e.tag, str) and _local(e) == "DTE"]


def _p(el, path: str):
    for name in path.split("/"):
        el = _kids(el, name)[0]
    return el


def _doc(root):
    return _kids(_dtes(root)[0], "Documento")[0]


def _bump(el, delta: int = 1000) -> None:
    el.text = str(int(el.text) + delta)


def _mut(fn):
    """Build an attack that edits the signed bytes in place and keeps the original trust anchors."""
    def build(ctx: Ctx):
        root = _root(ctx.signed)
        fn(root, ctx)
        return _out(root), None, 0
    return build


def new_ctx(seed: int = 0) -> Ctx:
    pki = TestPki.create()
    d = doc_for(seed)
    return Ctx(pki, d, build_signed([d], pki), TestPki.create())


def judge(xml: bytes, trust: TrustConfig, idx: int) -> tuple[list, bool]:
    """(issues of that DTE from the crypto layer, accepted?). Accepted = verified and no crypto error at all."""
    n = len(_dtes(_root(xml)))
    res = verify_dtes(xml, n, trust, TODAY)
    issues = res[idx] if idx < len(res) else []
    codes = {i.code for i in issues}
    errors = {i.code for i in issues if i.severity == "error"}
    return issues, bool(codes & {OK_SIG}) and bool(codes & {OK_TED}) and not (errors & set(CRYPTO_CODES))


# ------------------------------------------------------------------ content tampering after signing

def _t_total(r, c): _bump(_p(_doc(r), "Encabezado/Totales/MntTotal"))
def _t_folio(r, c): _bump(_p(_doc(r), "Encabezado/IdDoc/Folio"), 1)
def _t_rut(r, c): _p(_doc(r), "Encabezado/Emisor/RUTEmisor").text = "76123456-0"
def _t_fecha(r, c): _p(_doc(r), "Encabezado/IdDoc/FchEmis").text = "2026-01-02"
def _t_item(r, c): _bump(_kids(_doc(r), "Detalle")[0].find(f"{{{NS}}}MontoItem"))


def _t_total_and_ted(r, c):
    d = _doc(r)
    _bump(_p(d, "Encabezado/Totales/MntTotal"))
    _bump(_p(d, "TED/DD/MNT"))


def _t_ted_only(r, c): _bump(_p(_doc(r), "TED/DD/MNT"))


def _t_digest_fixed(r, c):
    """The attacker edits the content and recomputes the DigestValue, but cannot re-sign SignedInfo."""
    d = _doc(r)
    _bump(_p(d, "Encabezado/Totales/MntTotal"))
    sig = _kids(_dtes(r)[0], "Signature")[0]
    dv = sig.find(f".//{{{DS}}}DigestValue")
    dv.text = _b64(hashlib.sha1(c14n(d)).digest())


def _flip(text: str) -> str:
    raw = bytearray(base64.b64decode(text))
    raw[len(raw) // 2] ^= 0x01
    return base64.b64encode(bytes(raw)).decode()


def _t_sigvalue(r, c):
    sv = _kids(_dtes(r)[0], "Signature")[0].find(f"{{{DS}}}SignatureValue")
    sv.text = _flip(sv.text)


def _t_frmt(r, c):
    f = _p(_doc(r), "TED/FRMT")
    f.text = _flip(f.text)


def _t_frma(r, c):
    f = _p(_doc(r), "TED/DD/CAF/FRMA")
    f.text = _flip(f.text)


# ------------------------------------------------------------------ CAF / TED attacks

def _a_caf_swapped(ctx: Ctx):
    """New CAF key in the DA (FRMA kept) and a fresh FRMT from it; the insider re-signs the XMLDSig."""
    root = _root(ctx.signed)
    d = _doc(root)
    dd, da = _p(d, "TED/DD"), _p(d, "TED/DD/CAF/DA")
    key = new_key(1024)
    n = key.public_key().public_numbers()
    _p(da, "RSAPK/M").text, _p(da, "RSAPK/E").text = _b64(_i2b(n.n)), _b64(_i2b(n.e))
    from .sig import ser_ted_part
    _p(d, "TED/FRMT").text = _b64(_sign(key, ser_ted_part(dd)))
    return resign(_out(root), ctx.pki.signer), None, 0


def _a_caf_own_authority(ctx: Ctx):
    """TED fully signed by an attacker's own 'SII' and CAF; XMLDSig by the legitimate signer."""
    xml = sign_envelope(build_envio([ctx.victim]), ctx.pki, ted_pki=ctx.attacker_pki)
    return xml, None, 0


def _a_caf_of_another_rut(ctx: Ctx):
    """A real CAF issued to somebody else (valid FRMA) used to stamp a document in the victim's name."""
    return sign_envelope(build_envio([ctx.victim]), ctx.pki, caf_re="77000000-0"), None, 0


def _a_ted_forged_by_signer(ctx: Ctx):
    """An insider with the signing certificate edits the amount in header and TED, then re-signs the XMLDSig. The
    XMLDSig is valid; only the CAF-key signature (FRMT) can expose it."""
    root = _root(ctx.signed)
    d = _doc(root)
    _bump(_p(d, "Encabezado/Totales/MntTotal"), 5000)
    _bump(_p(d, "TED/DD/MNT"), 5000)
    return resign(_out(root), ctx.pki.signer), None, 0


# ------------------------------------------------------------------ keys and certificates

def _a_attacker_ca(ctx: Ctx):
    """Everything validly signed, but by an attacker's own CA, certificate and CAF authority."""
    return build_signed([ctx.victim], ctx.attacker_pki), None, 0


def _a_attacker_ca_xmldsig_only(ctx: Ctx):
    """Genuine TED/CAF, but the XMLDSig is made with an attacker's own CA and certificate."""
    return sign_envelope(build_envio([ctx.victim]), ctx.pki, signer=ctx.attacker_pki.signer), None, 0


def _a_legit_cert_attacker_key(ctx: Ctx):
    s = Signer(new_key(), ctx.pki.signer.cert)
    return resign(ctx.signed, s), None, 0


def _a_keyvalue_swapped(ctx: Ctx):
    root = _root(ctx.signed)
    n = new_key().public_key().public_numbers()
    kv = _kids(_dtes(root)[0], "Signature")[0].find(f".//{{{DS}}}RSAKeyValue")
    kv.find(f"{{{DS}}}Modulus").text, kv.find(f"{{{DS}}}Exponent").text = _b64(_i2b(n.n)), _b64(_i2b(n.e))
    return _out(root), None, 0


def _a_no_keyinfo(ctx: Ctx):
    root = _root(ctx.signed)
    sig = _kids(_dtes(root)[0], "Signature")[0]
    sig.remove(sig.find(f"{{{DS}}}KeyInfo"))
    return _out(root), None, 0


def _a_bare_key_only(ctx: Ctx):
    root = _root(ctx.signed)
    ki = _kids(_dtes(root)[0], "Signature")[0].find(f"{{{DS}}}KeyInfo")
    ki.remove(ki.find(f"{{{DS}}}X509Data"))
    return _out(root), None, 0


def _a_cert(kind: str):
    def build(ctx: Ctx):
        pki = ctx.pki
        if kind == "expired":
            s = pki.other_signer(not_before=_utc(2023), not_after=_utc(2025))
        elif kind == "not_yet_valid":
            s = pki.other_signer(not_before=_utc(2031), not_after=_utc(2033))
        elif kind == "no_signature_usage":
            s = pki.other_signer(digital_signature=False)
        elif kind == "ca_flag":
            s = pki.other_signer(is_ca=True)
        else:
            raise ValueError(kind)
        return build_signed([ctx.victim], pki, signer=s), None, 0
    return build


def _a_expired_ca(ctx: Ctx):
    old = TestPki.create(ca_validity=(_utc(2023), _utc(2025, 6)), signer_validity=(_utc(2023), _utc(2025, 6)))
    return build_signed([ctx.victim], old), old.trust(), 0


# ------------------------------------------------------------------ signature wrapping (XSW) and partial coverage

def _a_xsw_object(ctx: Ctx):
    """Classic wrapping: the signed original is hidden in a ds:Object; a forged Documento takes its place."""
    root = _root(ctx.signed)
    dte = _dtes(root)[0]
    orig = _kids(dte, "Documento")[0]
    sig = _kids(dte, "Signature")[0]
    forged = deepcopy(orig)
    forged.set("ID", "FORGED1")
    _bump(_p(forged, "Encabezado/Totales/MntTotal"), 9000)
    obj = etree.SubElement(sig, f"{{{DS}}}Object")
    dte.remove(orig)
    obj.append(orig)
    dte.insert(0, forged)
    return _out(root), None, 0


def _a_xsw_same_id(ctx: Ctx):
    root = _root(ctx.signed)
    dte = _dtes(root)[0]
    orig = _kids(dte, "Documento")[0]
    sig = _kids(dte, "Signature")[0]
    forged = deepcopy(orig)
    _bump(_p(forged, "Encabezado/Totales/MntTotal"), 9000)   # same ID as the original
    obj = etree.SubElement(sig, f"{{{DS}}}Object")
    dte.remove(orig)
    obj.append(orig)
    dte.insert(0, forged)
    return _out(root), None, 0


def _a_xsw_two_documentos(ctx: Ctx):
    root = _root(ctx.signed)
    dte = _dtes(root)[0]
    orig = _kids(dte, "Documento")[0]
    forged = deepcopy(orig)
    _bump(_p(forged, "Encabezado/Totales/MntTotal"), 9000)
    dte.insert(0, forged)
    return _out(root), None, 0


def _a_xsw_borrowed_signature(ctx: Ctx):
    """A forged DTE carrying the genuine signature of ANOTHER DTE in the same envelope."""
    other = doc_for(1)
    other = other.with_(rut_emisor=other.rut_emisor)
    xml = build_signed([other, ctx.victim], ctx.pki)
    root = _root(xml)
    a, b = _dtes(root)
    sig_a = _kids(a, "Signature")[0]
    doc_b = _kids(b, "Documento")[0]
    _bump(_p(doc_b, "Encabezado/Totales/MntTotal"), 7000)
    b.remove(_kids(b, "Signature")[0])
    b.append(deepcopy(sig_a))
    return _out(root), None, 1


def _a_partial(ctx: Ctx):
    """The legitimate signer signed only the Encabezado; the attacker edits the Detalle afterwards."""
    xml = sign_envelope(build_envio([ctx.victim]), ctx.pki, sign_target="Encabezado")
    root = _root(xml)
    _bump(_kids(_doc(root), "Detalle")[0].find(f"{{{NS}}}MontoItem"), 5000)
    return _out(root), None, 0


def _a_two_signatures(ctx: Ctx):
    root = _root(ctx.signed)
    dte = _dtes(root)[0]
    dte.append(deepcopy(_kids(dte, "Signature")[0]))
    return _out(root), None, 0


def _a_sig_in_other_ns(ctx: Ctx):
    root = _root(ctx.signed)
    sig = _kids(_dtes(root)[0], "Signature")[0]
    sig.tag = "{urn:evil}Signature"
    return _out(root), None, 0


def _a_sig_inside_documento(ctx: Ctx):
    root = _root(ctx.signed)
    dte = _dtes(root)[0]
    sig = _kids(dte, "Signature")[0]
    dte.remove(sig)
    _doc(root).append(sig)
    return _out(root), None, 0


# ------------------------------------------------------------------ URI, transform and algorithm tricks (re-signed by the legit signer)

def _resigned_with(ctx: Ctx, edit):
    """Edit SignedInfo, then sign it with the legitimate key: the structure is the only thing wrong."""
    root = _root(ctx.signed)
    dte = _dtes(root)[0]
    sig = _kids(dte, "Signature")[0]
    si = sig.find(f"{{{DS}}}SignedInfo")
    edit(si, root)
    sv = sig.find(f"{{{DS}}}SignatureValue")
    from cryptography.hazmat.primitives import hashes
    sv.text = _b64(_sign(ctx.pki.signer.key, c14n(si), hashes.SHA1))
    return _out(root), None, 0


def _a_uri(uri: str):
    """`uri` may use {ID} (the real Documento ID) and {id} (lower-cased), to build look-alike references."""
    def build(ctx: Ctx):
        def edit(si, root):
            ref = si.find(f"{{{DS}}}Reference")
            real = ref.get("URI").lstrip("#")
            ref.set("URI", uri.replace("{ID}", real).replace("{id}", real.lower()))
        return _resigned_with(ctx, edit)
    return build


def _a_transform(alg: str):
    def build(ctx: Ctx):
        def edit(si, root):
            tr = si.find(f".//{{{DS}}}Transforms")
            etree.SubElement(tr, f"{{{DS}}}Transform", Algorithm=alg)
        return _resigned_with(ctx, edit)
    return build


def _a_sigmethod(alg: str):
    def build(ctx: Ctx):
        return _resigned_with(ctx, lambda si, root: si.find(f"{{{DS}}}SignatureMethod").set("Algorithm", alg))
    return build


def _a_digestmethod(alg: str):
    def build(ctx: Ctx):
        return _resigned_with(ctx, lambda si, root: si.find(f".//{{{DS}}}DigestMethod").set("Algorithm", alg))
    return build


def _a_second_reference(ctx: Ctx):
    def edit(si, root):
        si.append(deepcopy(si.find(f"{{{DS}}}Reference")))
    return _resigned_with(ctx, edit)


def _a_hmac(ctx: Ctx):
    """Algorithm confusion: claim HMAC-SHA1 keyed with the public certificate bytes (the attacker knows them)."""
    import hmac as _hmac
    root = _root(ctx.signed)
    sig = _kids(_dtes(root)[0], "Signature")[0]
    si = sig.find(f"{{{DS}}}SignedInfo")
    si.find(f"{{{DS}}}SignatureMethod").set("Algorithm", "http://www.w3.org/2000/09/xmldsig#hmac-sha1")
    from cryptography.hazmat.primitives import serialization
    key = ctx.pki.signer.cert.public_bytes(serialization.Encoding.DER)
    sig.find(f"{{{DS}}}SignatureValue").text = _b64(_hmac.new(key, c14n(si), hashlib.sha1).digest())
    return _out(root), None, 0


S = frozenset
ATTACKS: list[Attack] = [
    # content edited after signing
    Attack("edit_total", "content", S({"SIGNATURE_INVALID"}), _mut(_t_total)),
    Attack("edit_folio", "content", S({"SIGNATURE_INVALID"}), _mut(_t_folio)),
    Attack("edit_issuer_rut", "content", S({"SIGNATURE_INVALID"}), _mut(_t_rut)),
    Attack("edit_date", "content", S({"SIGNATURE_INVALID"}), _mut(_t_fecha)),
    Attack("edit_line_amount", "content", S({"SIGNATURE_INVALID"}), _mut(_t_item)),
    Attack("edit_total_and_ted_amount", "content", S({"SIGNATURE_INVALID", "TED_SIGNATURE_INVALID"}), _mut(_t_total_and_ted)),
    Attack("edit_ted_amount_only", "content", S({"SIGNATURE_INVALID", "TED_SIGNATURE_INVALID"}), _mut(_t_ted_only)),
    Attack("digest_recomputed_not_resigned", "content", S({"SIGNATURE_INVALID"}), _mut(_t_digest_fixed)),
    Attack("signature_value_bitflip", "content", S({"SIGNATURE_INVALID"}), _mut(_t_sigvalue)),
    Attack("frmt_bitflip", "ted", S({"TED_SIGNATURE_INVALID", "SIGNATURE_INVALID"}), _mut(_t_frmt)),
    Attack("frma_bitflip", "ted", S({"CAF_SIGNATURE_INVALID", "SIGNATURE_INVALID"}), _mut(_t_frma)),
    # TED and CAF, with a valid XMLDSig
    Attack("caf_key_swapped_by_insider", "ted", S({"CAF_SIGNATURE_INVALID"}), _a_caf_swapped),
    Attack("caf_from_attacker_authority", "ted", S({"CAF_SIGNATURE_INVALID"}), _a_caf_own_authority),
    Attack("caf_issued_to_another_rut", "ted", S({"CAF_MISMATCH"}), _a_caf_of_another_rut),
    Attack("insider_edits_amount_and_resigns", "ted", S({"TED_SIGNATURE_INVALID"}), _a_ted_forged_by_signer),
    # keys and certificates
    Attack("attacker_ca_and_certificate", "key", S({"SIGNATURE_UNTRUSTED"}), _a_attacker_ca),
    Attack("attacker_ca_certificate_on_xmldsig", "key", S({"SIGNATURE_UNTRUSTED"}), _a_attacker_ca_xmldsig_only),
    Attack("legit_cert_attacker_key", "key", S({"SIGNATURE_INVALID"}), _a_legit_cert_attacker_key),
    Attack("keyvalue_swapped", "key", S({"SIGNATURE_UNTRUSTED"}), _a_keyvalue_swapped),
    Attack("no_keyinfo", "key", S({"SIGNATURE_UNTRUSTED"}), _a_no_keyinfo),
    Attack("bare_key_without_certificate", "key", S({"SIGNATURE_UNTRUSTED"}), _a_bare_key_only),
    Attack("signer_certificate_expired", "cert", S({"SIGNATURE_CERT_INVALID"}), _a_cert("expired")),
    Attack("signer_certificate_not_yet_valid", "cert", S({"SIGNATURE_CERT_INVALID"}), _a_cert("not_yet_valid")),
    Attack("certificate_without_signature_usage", "cert", S({"SIGNATURE_CERT_INVALID"}), _a_cert("no_signature_usage")),
    Attack("certificate_is_a_ca", "cert", S({"SIGNATURE_CERT_INVALID"}), _a_cert("ca_flag")),
    Attack("trust_anchor_expired", "cert", S({"SIGNATURE_CERT_INVALID"}), _a_expired_ca),
    # wrapping and coverage
    Attack("xsw_original_hidden_in_object", "wrapping", S({"SIGNATURE_STRUCTURE_REJECTED"}), _a_xsw_object),
    Attack("xsw_forged_reuses_signed_id", "wrapping", S({"SIGNATURE_STRUCTURE_REJECTED"}), _a_xsw_same_id),
    Attack("xsw_two_documentos", "wrapping", S({"SIGNATURE_STRUCTURE_REJECTED"}), _a_xsw_two_documentos),
    Attack("xsw_borrowed_signature_of_other_dte", "wrapping", S({"SIGNATURE_STRUCTURE_REJECTED"}), _a_xsw_borrowed_signature),
    Attack("partial_coverage_encabezado_only", "wrapping", S({"SIGNATURE_STRUCTURE_REJECTED"}), _a_partial),
    Attack("two_signatures", "wrapping", S({"SIGNATURE_STRUCTURE_REJECTED"}), _a_two_signatures),
    Attack("signature_in_foreign_namespace", "wrapping", S({"SIGNATURE_STRUCTURE_REJECTED"}), _a_sig_in_other_ns),
    Attack("signature_moved_inside_documento", "wrapping", S({"SIGNATURE_STRUCTURE_REJECTED"}), _a_sig_inside_documento),
    # URI, transform, algorithm (signed by the legitimate key so only the structure is wrong)
    Attack("uri_empty_whole_document", "uri", S({"SIGNATURE_STRUCTURE_REJECTED"}), _a_uri("")),
    Attack("uri_xpointer", "uri", S({"SIGNATURE_STRUCTURE_REJECTED"}), _a_uri("#xpointer(/)")),
    Attack("uri_external_http", "uri", S({"SIGNATURE_STRUCTURE_REJECTED"}), _a_uri("http://evil.example/doc.xml")),
    Attack("uri_external_file", "uri", S({"SIGNATURE_STRUCTURE_REJECTED"}), _a_uri("file:///etc/passwd")),
    Attack("uri_wrong_case", "uri", S({"SIGNATURE_STRUCTURE_REJECTED"}), _a_uri("#{id}")),
    Attack("uri_leading_space", "uri", S({"SIGNATURE_STRUCTURE_REJECTED"}), _a_uri(" #{ID}")),
    Attack("transform_xpath", "transform", S({"SIGNATURE_STRUCTURE_REJECTED"}), _a_transform("http://www.w3.org/TR/1999/REC-xpath-19991116")),
    Attack("transform_xslt", "transform", S({"SIGNATURE_STRUCTURE_REJECTED"}), _a_transform("http://www.w3.org/TR/1999/REC-xslt-19991116")),
    Attack("transform_base64", "transform", S({"SIGNATURE_STRUCTURE_REJECTED"}), _a_transform("http://www.w3.org/2000/09/xmldsig#base64")),
    Attack("second_reference", "transform", S({"SIGNATURE_STRUCTURE_REJECTED"}), _a_second_reference),
    Attack("algorithm_rsa_md5", "algorithm", S({"SIGNATURE_STRUCTURE_REJECTED"}), _a_sigmethod("http://www.w3.org/2001/04/xmldsig-more#rsa-md5")),
    Attack("algorithm_hmac_confusion", "algorithm", S({"SIGNATURE_STRUCTURE_REJECTED"}), _a_hmac),
    Attack("digest_md5", "algorithm", S({"SIGNATURE_STRUCTURE_REJECTED"}), _a_digestmethod("http://www.w3.org/2001/04/xmldsig-more#md5")),
]

# The documents the corpus is run against: one of each printed shape (affected, exempt, credit note).
SEEDS = (0, 2, 5)


def run_attack(ctx: Ctx, attack: Attack) -> tuple[list, bool, bool]:
    """(crypto issues, accepted, expected code raised)."""
    xml, trust, idx = attack.build(ctx)
    issues, accepted = judge(xml, trust or ctx.pki.trust(), idx)
    raised = {i.code for i in issues if i.severity == "error"}
    return issues, accepted, bool(raised & attack.expect)
