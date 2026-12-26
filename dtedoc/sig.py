"""Real signature verification for DTE XML: XMLDSig on the DTE, and the TED stamp with its CAF.

READ THIS FIRST. What "verified" means here:
  * the verification logic is real (c14n, digest, RSA PKCS#1 v1.5, certificate chain, wrapping defences);
  * but it can only ever be run against trust anchors YOU supply, and this repository only ships and tests
    SELF-GENERATED TEST keys (see testpki.py). A real SII CAF and a real digital certificate cannot be obtained at
    zero cost, so nothing here validates a document against the real SII or its real trust chain.
  * therefore the success code is SIGNATURE_VERIFIED_AGAINST_TEST_KEY, never "valid"; and with no trust anchors the
    code stays SIGNATURE_NOT_VERIFIED.

What is modelled and NOT checked against the real SII: the exact byte string the SII signs for the TED's FRMT (we
use the DD element serialised without namespace declarations or inter-element whitespace, ISO-8859-1), CAF validity
dates and authorisation (FA/IDK are read, not enforced), certificate revocation, and the envelope-level signature
over SetDTE (not generated and not verified).

Every defence below has a name so the tests can switch it off one at a time and show an attack then gets through.
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import re
from copy import deepcopy
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime, time, timezone
from pathlib import Path

from cryptography import x509
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from lxml import etree

from .model import Issue

NS = "http://www.sii.cl/SiiDte"
DS = "http://www.w3.org/2000/09/xmldsig#"
C14N = "http://www.w3.org/TR/2001/REC-xml-c14n-20010315"
EXC_C14N = "http://www.w3.org/2001/10/xml-exc-c14n#"
ENVELOPED = "http://www.w3.org/2000/09/xmldsig#enveloped-signature"
RSA_SHA1 = "http://www.w3.org/2000/09/xmldsig#rsa-sha1"
RSA_SHA256 = "http://www.w3.org/2001/04/xmldsig-more#rsa-sha256"
SHA1_URI = "http://www.w3.org/2000/09/xmldsig#sha1"
SHA256_URI = "http://www.w3.org/2001/04/xmlenc#sha256"

SIG_HASH = {RSA_SHA1: hashes.SHA1, RSA_SHA256: hashes.SHA256}
DIGEST_HASH = {SHA1_URI: "sha1", SHA256_URI: "sha256"}
ALLOWED_C14N = {C14N, EXC_C14N}
ALLOWED_TRANSFORMS = {C14N, EXC_C14N, ENVELOPED}
MIN_RSA_BITS = 1024  # real CAF keys are 1024-bit; certificates should be 2048
_ID_URI = re.compile(r"^#([A-Za-z_][A-Za-z0-9_.\-]*)$")

OK_SIG = "SIGNATURE_VERIFIED_AGAINST_TEST_KEY"
NOT_SIG = "SIGNATURE_NOT_VERIFIED"
OK_TED = "TED_VERIFIED_AGAINST_TEST_KEY"
NOT_TED = "TED_NOT_VERIFIED"
CRYPTO_CODES = ("SIGNATURE_INVALID", "SIGNATURE_UNTRUSTED", "SIGNATURE_CERT_INVALID", "SIGNATURE_STRUCTURE_REJECTED",
                "TED_SIGNATURE_INVALID", "CAF_SIGNATURE_INVALID", "CAF_MISMATCH")

# ------------------------------------------------------------------ switches for the mutation tests

_OFF: set[str] = set()
DEFENCES = ("parser_agreement", "namespace_check", "signature_position", "signature_inside_documento", "single_reference",
            "algorithm_allowlist", "uri_syntax", "transform_allowlist", "unique_id", "reference_binds_documento",
            "digest_check", "signature_value_check", "cert_chain", "cert_validity", "cert_key_usage", "key_size",
            "keyvalue_matches_cert", "frma_check", "frmt_check", "caf_matches_dd")


def _on(name: str) -> bool:
    return name not in _OFF


@contextmanager
def disabled(name: str):
    """Test helper: run with one defence switched off (never used in production code paths)."""
    assert name in DEFENCES, name
    _OFF.add(name)
    try:
        yield
    finally:
        _OFF.discard(name)


# ------------------------------------------------------------------ trust

@dataclass(frozen=True)
class TrustConfig:
    """Trust anchors supplied by the caller. This repo only builds these from self-generated TEST material."""
    ca_certs: tuple = ()                 # x509.Certificate: who may issue signing certificates
    caf_authority_keys: tuple = ()       # RSA public keys: who may sign a CAF's DA (the SII's role)


def load_trust(folder: str | Path) -> TrustConfig:
    f = Path(folder)
    ca = x509.load_pem_x509_certificate((f / "ca.pem").read_bytes())
    auth = serialization.load_pem_public_key((f / "caf_authority.pem").read_bytes())
    if not isinstance(auth, rsa.RSAPublicKey):
        raise ValueError("caf_authority.pem must hold an RSA public key")
    return TrustConfig((ca,), (auth,))


# ------------------------------------------------------------------ parsing helpers

def lxml_parse(raw: bytes):
    """Second parse of bytes that already passed the defusedxml gate (no DTD, no entities, size cap). The options
    are belt and braces; comments and PIs are dropped so every reader sees the same text nodes."""
    parser = etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False, dtd_validation=False,
                             huge_tree=False, remove_comments=True, remove_pis=True)
    return etree.fromstring(raw, parser)


def _is_el(e) -> bool:
    return isinstance(e.tag, str)


def _local(e) -> str:
    return etree.QName(e).localname


def _ns(e) -> str | None:
    return etree.QName(e).namespace


def _kids(e, local: str) -> list:
    return [c for c in e if _is_el(c) and _local(c) == local]


def _one(e, ns: str, local: str):
    found = [c for c in e if _is_el(c) and _local(c) == local and _ns(c) == ns]
    return found[0] if len(found) == 1 else None


def _b64(txt: str | None) -> bytes | None:
    if txt is None:
        return None
    try:
        return base64.b64decode("".join(txt.split()), validate=True)
    except (binascii.Error, ValueError):
        return None


def _reject(code: str, msg: str) -> list[Issue]:
    return [Issue(code, "error", msg)]


def c14n(el, algorithm: str = C14N) -> bytes:
    """Canonical form of `el` as a node-set taken from its document (XMLDSig same-document reference).

    lxml's own c14n of a sub-element copies it out as if it were a root, which silently drops inherited namespace
    declarations that the element does not use (e.g. xmlns:ds on the Documento). The standard includes them, so we
    re-declare every in-scope namespace on a standalone copy first. An independent library (signxml) disagreed with
    the naive version; that is how this was found (see tests/test_sig.py, interoperability)."""
    copy = etree.Element(el.tag, attrib=dict(el.attrib), nsmap=el.nsmap)
    copy.text = el.text
    for child in el:
        copy.append(deepcopy(child))
    return etree.tostring(copy, method="c14n", exclusive=(algorithm == EXC_C14N), with_comments=False)


def ser_ted_part(el) -> bytes:
    """The byte string signed for DA (by the CAF authority) and DD (by the CAF key): the element and its descendants
    with local names only, no namespace declarations, no whitespace between elements, ISO-8859-1. This is how the
    SII's public documentation describes the string; it is NOT verified here against a real stamp."""
    def esc(s: str) -> str:
        return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

    def rec(e) -> str:
        kids = [c for c in e if _is_el(c)]
        attrs = "".join(f' {etree.QName(k).localname}="{esc(v)}"' for k, v in e.attrib.items())
        inner = "".join(rec(c) for c in kids) if kids else esc(e.text or "")
        return f"<{_local(e)}{attrs}>{inner}</{_local(e)}>"
    return rec(el).encode("iso-8859-1", "xmlcharrefreplace")


def _public_key_from_rsapk(rsapk) -> rsa.RSAPublicKey | None:
    m, e = _b64(_text(rsapk, "M")), _b64(_text(rsapk, "E"))
    if not m or not e:
        return None
    try:
        return rsa.RSAPublicNumbers(int.from_bytes(e, "big"), int.from_bytes(m, "big")).public_key()
    except ValueError:
        return None


def _text(e, local: str) -> str | None:
    kids = _kids(e, local) if e is not None else []
    return kids[0].text if len(kids) == 1 and kids[0].text is not None else None


# ------------------------------------------------------------------ XMLDSig on the DTE

def verify_dte(dte, root, trust: TrustConfig, today: date) -> list[Issue]:
    """Verify the Signature that covers this DTE's Documento and the TED/CAF inside it. Returns the issues to add."""
    return _verify_signature(dte, root, trust, today) + _verify_ted(dte, trust)


def verify_dtes(raw: bytes, n_expected: int, trust: TrustConfig, today: date) -> list[list[Issue]]:
    """One list of issues per DTE, in document order (the same order parse_xml uses). Fail closed on any doubt."""
    try:
        root = lxml_parse(raw)
    except (etree.XMLSyntaxError, ValueError) as e:
        return [_reject("SIGNATURE_STRUCTURE_REJECTED", f"second parse failed: {str(e)[:60]}") for _ in range(n_expected)]
    dtes = [e for e in root.iter() if _is_el(e) and _local(e) == "DTE"]
    if _on("parser_agreement") and len(dtes) != n_expected:
        return [_reject("SIGNATURE_STRUCTURE_REJECTED", "the two parsers disagree on how many DTE there are")
                for _ in range(n_expected)]
    return [verify_dte(d, root, trust, today) for d in dtes]


def _verify_signature(dte, root, trust: TrustConfig, today: date) -> list[Issue]:
    docs = _kids(dte, "Documento")
    sigs = _kids(dte, "Signature")
    if _on("signature_position"):
        if len(docs) != 1:
            return _reject("SIGNATURE_STRUCTURE_REJECTED", "a DTE must hold exactly one Documento")
        if not sigs:
            if any(_is_el(x) and _local(x) == "Signature" for x in dte.iter() if x is not dte):
                return _reject("SIGNATURE_STRUCTURE_REJECTED", "a Signature exists but not as a direct child of the DTE")
            return []  # truly missing: validate() already reports SIGNATURE_MISSING
        if len(sigs) != 1:
            return _reject("SIGNATURE_STRUCTURE_REJECTED", "more than one Signature in the DTE")
    elif not sigs or not docs:
        return []
    doc, sig = docs[0], sigs[0]
    if _on("namespace_check") and (_ns(sig) != DS or _ns(doc) != NS):
        return _reject("SIGNATURE_STRUCTURE_REJECTED", "Signature or Documento is not in its expected namespace")
    if _on("signature_inside_documento") and any(_local(x) == "Signature" for x in doc.iter() if _is_el(x)):
        return _reject("SIGNATURE_STRUCTURE_REJECTED", "a Signature element inside the signed Documento")

    si, sv, ki = _one(sig, DS, "SignedInfo"), _one(sig, DS, "SignatureValue"), _one(sig, DS, "KeyInfo")
    if si is None or sv is None:
        return _reject("SIGNATURE_STRUCTURE_REJECTED", "SignedInfo or SignatureValue missing or repeated")
    cm, sm = _one(si, DS, "CanonicalizationMethod"), _one(si, DS, "SignatureMethod")
    refs = [c for c in si if _is_el(c) and _local(c) == "Reference"]
    if cm is None or sm is None:
        return _reject("SIGNATURE_STRUCTURE_REJECTED", "CanonicalizationMethod or SignatureMethod missing")
    c_alg, s_alg = cm.get("Algorithm"), sm.get("Algorithm")
    if _on("algorithm_allowlist") and (c_alg not in ALLOWED_C14N or s_alg not in SIG_HASH):
        return _reject("SIGNATURE_STRUCTURE_REJECTED", f"algorithm not accepted: {str(s_alg if s_alg not in SIG_HASH else c_alg)[-40:]}")
    if _on("single_reference") and len(refs) != 1:
        return _reject("SIGNATURE_STRUCTURE_REJECTED", "SignedInfo must hold exactly one Reference")
    if not refs:
        return _reject("SIGNATURE_STRUCTURE_REJECTED", "no Reference")
    ref = refs[0]

    uri = ref.get("URI") or ""
    m = _ID_URI.match(uri)
    if _on("uri_syntax") and not m:
        return _reject("SIGNATURE_STRUCTURE_REJECTED", f"Reference URI must be a same-document #ID, got {uri[:40]!r}")
    ident = m.group(1) if m else uri.lstrip("#")

    transforms = _one(ref, DS, "Transforms")
    t_algs = [t.get("Algorithm") for t in transforms if _is_el(t)] if transforms is not None else []
    if _on("transform_allowlist") and any(a not in ALLOWED_TRANSFORMS for a in t_algs):
        return _reject("SIGNATURE_STRUCTURE_REJECTED", "a Transform outside the allow-list (only c14n and enveloped)")
    dm, dv = _one(ref, DS, "DigestMethod"), _one(ref, DS, "DigestValue")
    if dm is None or dv is None:
        return _reject("SIGNATURE_STRUCTURE_REJECTED", "DigestMethod or DigestValue missing")
    d_alg = dm.get("Algorithm")
    if d_alg not in DIGEST_HASH and _on("algorithm_allowlist"):
        return _reject("SIGNATURE_STRUCTURE_REJECTED", "digest algorithm not accepted")

    targets = root.xpath("//*[@ID=$v]", v=ident)
    if _on("unique_id") and len(targets) != 1:
        return _reject("SIGNATURE_STRUCTURE_REJECTED", f"the ID {ident!r} must identify exactly one element, found {len(targets)}")
    target = targets[0] if targets else None
    if _on("reference_binds_documento") and target is not doc:
        return _reject("SIGNATURE_STRUCTURE_REJECTED", "the Reference does not point at the Documento being validated")
    if target is None:
        return _reject("SIGNATURE_STRUCTURE_REJECTED", "the Reference points at nothing")

    # certificate and key: chain to the supplied trust anchors, then check the signature value with that key
    cert_issues, pub = _check_cert(ki, trust, today)
    if cert_issues:
        return cert_issues
    sv_bytes = _b64(sv.text)
    try:
        hash_cls = SIG_HASH.get(s_alg, hashes.SHA1)
        if sv_bytes is None:
            raise InvalidSignature
        if _on("signature_value_check"):
            pub.verify(sv_bytes, c14n(si, c_alg), padding.PKCS1v15(), hash_cls())
    except InvalidSignature:
        return _reject("SIGNATURE_INVALID", "the RSA signature over SignedInfo does not verify with the certificate's key")
    # digest of the referenced element, canonicalised with the last c14n transform (default: inclusive c14n)
    c_t = [a for a in t_algs if a in ALLOWED_C14N]
    data = c14n(target, c_t[-1] if c_t else C14N)
    want = _b64(dv.text)
    got = hashlib.new(DIGEST_HASH.get(d_alg, "sha1"), data).digest()
    if _on("digest_check") and (want is None or not hmac.compare_digest(want, got)):
        return _reject("SIGNATURE_INVALID", "the digest of the Documento differs from the signed one: the content was modified")
    note = " (rsa-sha1 as in SII practice; SHA-1 is collision-weak)" if s_alg == RSA_SHA1 else ""
    return [Issue(OK_SIG, "info", "XMLDSig verified against the supplied TEST trust anchors" + note + "; NOT a validation by the SII")]


def _check_cert(ki, trust: TrustConfig, today: date):
    """Returns (issues, public key). Issues non-empty means reject."""
    if ki is None:
        return _reject("SIGNATURE_UNTRUSTED", "no KeyInfo: there is no certificate to chain to a trust anchor"), None
    x509data = _one(ki, DS, "X509Data")
    x5 = _one(x509data, DS, "X509Certificate") if x509data is not None else None
    der = _b64(x5.text) if x5 is not None else None
    if der is None:
        return _reject("SIGNATURE_UNTRUSTED", "no usable X509Certificate in KeyInfo: a bare key proves nothing"), None
    try:
        cert = x509.load_der_x509_certificate(der)
    except ValueError:
        return _reject("SIGNATURE_UNTRUSTED", "the X509Certificate cannot be parsed"), None
    pub = cert.public_key()
    if not isinstance(pub, rsa.RSAPublicKey):
        return _reject("SIGNATURE_UNTRUSTED", "the certificate key is not RSA"), None
    if _on("key_size") and pub.key_size < MIN_RSA_BITS:
        return _reject("SIGNATURE_CERT_INVALID", f"the certificate key has only {pub.key_size} bits"), None

    if _on("cert_chain"):
        issuer = next((ca for ca in trust.ca_certs if ca.subject == cert.issuer), None)
        if issuer is None:
            return _reject("SIGNATURE_UNTRUSTED", "the certificate was not issued by a supplied trust anchor"), None
        try:
            issuer.public_key().verify(cert.signature, cert.tbs_certificate_bytes, padding.PKCS1v15(),
                                       cert.signature_hash_algorithm)
        except (InvalidSignature, ValueError, TypeError):
            return _reject("SIGNATURE_UNTRUSTED", "the certificate's issuer signature does not verify"), None
        bad_ca = _validity_problem(issuer, today)
        if bad_ca and _on("cert_validity"):
            return _reject("SIGNATURE_CERT_INVALID", "trust anchor " + bad_ca), None
    if _on("cert_validity"):
        bad = _validity_problem(cert, today)
        if bad:
            return _reject("SIGNATURE_CERT_INVALID", "signing certificate " + bad), None
    if _on("cert_key_usage"):
        try:
            ku = cert.extensions.get_extension_for_class(x509.KeyUsage).value
            ok_ku = ku.digital_signature or ku.content_commitment
        except x509.ExtensionNotFound:
            ok_ku = True
        try:
            bc = cert.extensions.get_extension_for_class(x509.BasicConstraints).value
            if bc.ca:
                ok_ku = False
        except x509.ExtensionNotFound:
            pass
        if not ok_ku:
            return _reject("SIGNATURE_CERT_INVALID", "the certificate may not be used for signatures (key usage or CA flag)"), None

    kv = _one(ki, DS, "KeyValue")
    if _on("keyvalue_matches_cert") and kv is not None:
        rk = _one(kv, DS, "RSAKeyValue")
        mod, exp = (_b64(_text(rk, "Modulus")), _b64(_text(rk, "Exponent"))) if rk is not None else (None, None)
        n = pub.public_numbers()
        if mod is None or exp is None or int.from_bytes(mod, "big") != n.n or int.from_bytes(exp, "big") != n.e:
            return _reject("SIGNATURE_UNTRUSTED", "the KeyValue does not match the certificate's key"), None
    return [], pub


def _validity_problem(cert, today: date) -> str | None:
    moment = datetime.combine(today, time(12), tzinfo=timezone.utc)
    if moment < cert.not_valid_before_utc:
        return f"is not valid before {cert.not_valid_before_utc.date()}"
    if moment > cert.not_valid_after_utc:
        return f"expired on {cert.not_valid_after_utc.date()}"
    return None


# ------------------------------------------------------------------ TED and CAF

def _verify_ted(dte, trust: TrustConfig) -> list[Issue]:
    docs = _kids(dte, "Documento")
    if len(docs) != 1:
        return []
    teds = _kids(docs[0], "TED")
    if not teds:
        return []  # validate() reports TED_MISSING
    if len(teds) != 1:
        return _reject("TED_SIGNATURE_INVALID", "more than one TED in the Documento")
    ted = teds[0]
    dd, frmt = _one(ted, NS, "DD"), _one(ted, NS, "FRMT")
    caf = _one(dd, NS, "CAF") if dd is not None else None
    da, frma = (_one(caf, NS, "DA"), _one(caf, NS, "FRMA")) if caf is not None else (None, None)
    if None in (dd, frmt, caf, da, frma):
        return _reject("TED_SIGNATURE_INVALID", "the TED lacks DD, CAF/DA, FRMA or FRMT")
    if frma.get("algoritmo") != "SHA1withRSA" or frmt.get("algoritmo") != "SHA1withRSA":
        return _reject("TED_SIGNATURE_INVALID", "TED signature algorithm is not SHA1withRSA")

    if _on("frma_check"):
        sig = _b64(frma.text)
        ok = False
        for key in trust.caf_authority_keys:
            try:
                if sig is None:
                    break
                key.verify(sig, ser_ted_part(da), padding.PKCS1v15(), hashes.SHA1())
                ok = True
                break
            except InvalidSignature:
                continue
        if not ok:
            return _reject("CAF_SIGNATURE_INVALID", "the CAF's FRMA is not signed by a supplied CAF authority")
    caf_key = _public_key_from_rsapk(_one(da, NS, "RSAPK"))
    if caf_key is None or (_on("key_size") and caf_key.key_size < MIN_RSA_BITS):
        return _reject("CAF_MISMATCH", "the CAF public key is missing or too short")
    if _on("caf_matches_dd") and (_text(da, "RE") != _text(dd, "RE") or _text(da, "TD") != _text(dd, "TD")):
        return _reject("CAF_MISMATCH", "the CAF was issued for another RUT or document type than the TED states")
    if _on("frmt_check"):
        sig = _b64(frmt.text)
        try:
            if sig is None:
                raise InvalidSignature
            caf_key.verify(sig, ser_ted_part(dd), padding.PKCS1v15(), hashes.SHA1())
        except InvalidSignature:
            return _reject("TED_SIGNATURE_INVALID", "the TED's FRMT does not verify with the CAF key: the stamp was altered")
    return [Issue(OK_TED, "info", "TED and CAF verified against the supplied TEST authority; NOT a validation by the SII")]
