"""TEST-ONLY key material and signing for synthetic DTEs. Nothing here is real.

Everything is generated in memory when asked and never written to disk or committed: a throwaway CA, a signing
certificate issued by it, a "CAF authority" key standing in for the SII's role, and one 1024-bit CAF key per
(issuer RUT, document type). A real SII CAF and a real digital certificate cannot be obtained at zero cost, so a
document signed here proves the verifier works, not that any real document is authentic.

Only the PUBLIC trust anchors (ca.pem, caf_authority.pem) can be exported, by `python -m dtedoc sign-demo`.
"""
from __future__ import annotations

import base64
import hashlib
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.x509.oid import NameOID
from lxml import etree

from .sig import (C14N, DS, EXC_C14N, NS, RSA_SHA1, RSA_SHA256, SHA1_URI, SHA256_URI, TrustConfig, _kids, _local, c14n,
                  lxml_parse, ser_ted_part)
from .xmlio import build_envio

SIGN_BITS = 2048
CAF_BITS = 1024  # real CAF keys are 1024-bit; the verifier accepts >= 1024


def _utc(y: int, m: int = 1, d: int = 1) -> datetime:
    return datetime(y, m, d, tzinfo=timezone.utc)


def new_key(bits: int = SIGN_BITS) -> rsa.RSAPrivateKey:
    return rsa.generate_private_key(public_exponent=65537, key_size=bits)


def _name(cn: str) -> x509.Name:
    return x509.Name([x509.NameAttribute(NameOID.ORGANIZATION_NAME, "DTEDOC SYNTHETIC TEST"),
                      x509.NameAttribute(NameOID.COMMON_NAME, cn)])


def make_ca(cn: str = "DTEDOC TEST CA - NOT A REAL CA", *, not_before=_utc(2025), not_after=_utc(2035)):
    key = new_key()
    name = _name(cn)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(not_before).not_valid_after(not_after)
            .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
            .add_extension(x509.KeyUsage(False, False, False, False, False, True, True, False, False), critical=True)
            .sign(key, hashes.SHA256()))
    return key, cert


def issue_cert(ca_key, ca_cert, *, cn: str = "TEST SIGNER", key=None, not_before=_utc(2026), not_after=_utc(2030),
               digital_signature: bool = True, is_ca: bool = False):
    key = key or new_key()
    b = (x509.CertificateBuilder().subject_name(_name(cn)).issuer_name(ca_cert.subject).public_key(key.public_key())
         .serial_number(x509.random_serial_number()).not_valid_before(not_before).not_valid_after(not_after)
         .add_extension(x509.BasicConstraints(ca=is_ca, path_length=None), critical=True)
         .add_extension(x509.KeyUsage(digital_signature, False, False, False, False, False, False, False, False),
                        critical=True))
    return key, b.sign(ca_key, hashes.SHA256())


@dataclass
class Signer:
    key: rsa.RSAPrivateKey
    cert: x509.Certificate


@dataclass
class TestPki:
    __test__ = False  # not a unittest case, despite the name
    ca_key: rsa.RSAPrivateKey
    ca_cert: x509.Certificate
    signer: Signer
    authority_key: rsa.RSAPrivateKey          # stands in for the SII's CAF-signing key
    _cafs: dict = field(default_factory=dict)

    @classmethod
    def create(cls, *, ca_validity=(_utc(2025), _utc(2035)), signer_validity=(_utc(2026), _utc(2030))) -> "TestPki":
        ca_key, ca_cert = make_ca(not_before=ca_validity[0], not_after=ca_validity[1])
        k, c = issue_cert(ca_key, ca_cert, not_before=signer_validity[0], not_after=signer_validity[1])
        return cls(ca_key, ca_cert, Signer(k, c), new_key())

    def other_signer(self, **kw) -> Signer:
        """A signer certified by THIS CA with unusual properties (expired, no digital-signature usage, CA flag)."""
        k, c = issue_cert(self.ca_key, self.ca_cert, **kw)
        return Signer(k, c)

    def trust(self) -> TrustConfig:
        return TrustConfig((self.ca_cert,), (self.authority_key.public_key(),))

    def caf_key(self, re_: str, td: int) -> rsa.RSAPrivateKey:
        k = (re_, td)
        if k not in self._cafs:
            self._cafs[k] = new_key(CAF_BITS)
        return self._cafs[k]

    def export_trust(self, folder: str | Path) -> None:
        """Write only PUBLIC material: the test CA certificate and the test CAF authority's public key."""
        f = Path(folder)
        f.mkdir(parents=True, exist_ok=True)
        (f / "ca.pem").write_bytes(self.ca_cert.public_bytes(serialization.Encoding.PEM))
        (f / "caf_authority.pem").write_bytes(self.authority_key.public_key().public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo))


def _b64(b: bytes) -> str:
    return base64.b64encode(b).decode()


def _i2b(n: int) -> bytes:
    return n.to_bytes((n.bit_length() + 7) // 8, "big")


def _sign(key, data: bytes, hash_cls=hashes.SHA1) -> bytes:
    return key.sign(data, padding.PKCS1v15(), hash_cls())


def _set(parent, local: str, text: str) -> None:
    kids = _kids(parent, local)
    kids[0].text = text


def sign_ted(ted, pki: TestPki, *, caf_re: str | None = None) -> None:
    """Replace the placeholder CAF key, FRMA and FRMT of a generated TED with real signatures from the test keys.
    `caf_re` makes the CAF belong to ANOTHER RUT (to build the "someone else's CAF" attack)."""
    dd = _kids(ted, "DD")[0]
    caf = _kids(dd, "CAF")[0]
    da = _kids(caf, "DA")[0]
    re_, td = _kids(dd, "RE")[0].text, int(_kids(dd, "TD")[0].text)
    if caf_re is not None:
        _kids(da, "RE")[0].text = caf_re
    key = pki.caf_key(caf_re or re_, td)
    pub = key.public_key().public_numbers()
    rsapk = _kids(da, "RSAPK")[0]
    _set(rsapk, "M", _b64(_i2b(pub.n)))
    _set(rsapk, "E", _b64(_i2b(pub.e)))
    _kids(caf, "FRMA")[0].text = _b64(_sign(pki.authority_key, ser_ted_part(da)))
    _kids(ted, "FRMT")[0].text = _b64(_sign(key, ser_ted_part(dd)))


def _ds(tag: str, **attrs):
    return etree.Element(f"{{{DS}}}{tag}", attrs)


def make_signature(target, doc_id: str, signer: Signer, *, sig_alg: str = RSA_SHA1, c14n_alg: str = C14N,
                   include_keyvalue: bool = True):
    """Build the ds:Signature for `target` (which must already sit in its final place in the tree)."""
    hash_cls = hashes.SHA256 if sig_alg == RSA_SHA256 else hashes.SHA1
    digest_uri, digest_name = (SHA256_URI, "sha256") if sig_alg == RSA_SHA256 else (SHA1_URI, "sha1")
    sig = _ds("Signature")
    si = etree.SubElement(sig, f"{{{DS}}}SignedInfo")
    etree.SubElement(si, f"{{{DS}}}CanonicalizationMethod", Algorithm=c14n_alg)
    etree.SubElement(si, f"{{{DS}}}SignatureMethod", Algorithm=sig_alg)
    ref = etree.SubElement(si, f"{{{DS}}}Reference", URI=f"#{doc_id}")
    tr = etree.SubElement(ref, f"{{{DS}}}Transforms")
    etree.SubElement(tr, f"{{{DS}}}Transform", Algorithm=c14n_alg)
    etree.SubElement(ref, f"{{{DS}}}DigestMethod", Algorithm=digest_uri)
    etree.SubElement(ref, f"{{{DS}}}DigestValue").text = _b64(hashlib.new(digest_name, c14n(target, c14n_alg)).digest())
    sv = etree.SubElement(sig, f"{{{DS}}}SignatureValue")
    ki = etree.SubElement(sig, f"{{{DS}}}KeyInfo")
    if include_keyvalue:
        rk = etree.SubElement(etree.SubElement(ki, f"{{{DS}}}KeyValue"), f"{{{DS}}}RSAKeyValue")
        n = signer.cert.public_key().public_numbers()
        etree.SubElement(rk, f"{{{DS}}}Modulus").text = _b64(_i2b(n.n))
        etree.SubElement(rk, f"{{{DS}}}Exponent").text = _b64(_i2b(n.e))
    x5 = etree.SubElement(etree.SubElement(ki, f"{{{DS}}}X509Data"), f"{{{DS}}}X509Certificate")
    x5.text = _b64(signer.cert.public_bytes(serialization.Encoding.DER))
    return sig, si, sv, hash_cls, c14n_alg


def sign_envelope(xml: bytes, pki: TestPki, *, sig_alg: str = RSA_SHA1, signer: Signer | None = None,
                  c14n_alg: str = C14N, sign_teds: bool = True, ted_pki: TestPki | None = None,
                  caf_re: str | None = None, sign_target: str | None = None) -> bytes:
    """Sign every DTE of a generated (trusted, in-process) envelope: real TED/CAF signatures and a real XMLDSig.
    DTEs generated without a placeholder signature (has_signature=False) stay unsigned on purpose."""
    root = lxml_parse(xml)
    signer = signer or pki.signer
    for dte in [e for e in root.iter() if isinstance(e.tag, str) and _local(e) == "DTE"]:
        doc = _kids(dte, "Documento")[0]
        if sign_teds:
            for ted in _kids(doc, "TED"):
                sign_ted(ted, ted_pki or pki, caf_re=caf_re)
        placeholders = _kids(dte, "Signature")
        if not placeholders:
            continue
        dte.remove(placeholders[0])
        target = doc
        if sign_target:  # test hook: sign only a part of the Documento (the "partial coverage" attack)
            target = _kids(_kids(doc, "Encabezado")[0], sign_target)[0] if sign_target != "Encabezado" else _kids(doc, "Encabezado")[0]
            target.set("ID", "PART1")
        sig, si, sv, hash_cls, c_alg = make_signature(target, target.get("ID"), signer, sig_alg=sig_alg, c14n_alg=c14n_alg)
        dte.append(sig)  # in its final place, so the c14n below sees the same namespace context a verifier will
        sv.text = _b64(_sign(signer.key, c14n(si, c_alg), hash_cls))
    return etree.tostring(root, encoding="ISO-8859-1", xml_declaration=True)


def build_signed(dtes: list, pki: TestPki, **kw) -> bytes:
    return sign_envelope(build_envio(dtes), pki, **kw)


def resign(xml: bytes, signer: Signer, *, sig_alg: str = RSA_SHA1) -> bytes:
    """Re-create only the XMLDSig of every DTE (keeping whatever TED/CAF signatures are there), as an insider holding
    the signing certificate could after editing the document."""
    root = lxml_parse(xml)
    for dte in [e for e in root.iter() if isinstance(e.tag, str) and _local(e) == "DTE"]:
        doc = _kids(dte, "Documento")[0]
        for old in _kids(dte, "Signature"):
            dte.remove(old)
        sig, si, sv, hash_cls, c_alg = make_signature(doc, doc.get("ID"), signer, sig_alg=sig_alg)
        dte.append(sig)
        sv.text = _b64(_sign(signer.key, c14n(si, c_alg), hash_cls))
    return etree.tostring(root, encoding="ISO-8859-1", xml_declaration=True)
