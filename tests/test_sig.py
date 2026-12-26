"""Signature layer: real XMLDSig and TED/CAF verification against SELF-GENERATED test keys.

Passing here means the verifier behaves as designed against the attacks listed in dtedoc/sigattacks.py. It does not
mean any real document would verify: no real SII CAF or certificate is involved anywhere.
"""
import contextlib
import io
import tempfile
import unittest
import warnings
from copy import deepcopy
from pathlib import Path

warnings.filterwarnings("ignore")

from lxml import etree  # noqa: E402

from dtedoc import sig  # noqa: E402
from dtedoc.cli import main  # noqa: E402
from dtedoc.corpus import TODAY, doc_for, hostile_payloads  # noqa: E402
from dtedoc.pipeline import check_xml  # noqa: E402
from dtedoc.sigattacks import ATTACKS, SEEDS, new_ctx, run_attack  # noqa: E402
from dtedoc.testpki import TestPki, build_signed  # noqa: E402
from dtedoc.sig import RSA_SHA1, RSA_SHA256, OK_SIG, OK_TED, NOT_SIG, NOT_TED  # noqa: E402

try:
    import signxml  # noqa: F401
    HAVE_SIGNXML = True
except ImportError:  # the CI job "extras" installs it; the core job runs without
    HAVE_SIGNXML = False

# What the mutation analysis found (see reports/crypto_eval.md). A defence in NECESSARY lets at least one attack
# through when switched off; one in LAYERED does not because another layer stops the same attacks.
NECESSARY = {"signature_position", "single_reference", "algorithm_allowlist", "transform_allowlist",
             "reference_binds_documento", "digest_check", "signature_value_check", "cert_chain", "cert_validity",
             "cert_key_usage", "keyvalue_matches_cert", "frma_check", "frmt_check", "caf_matches_dd"}
LAYERED = {"parser_agreement", "namespace_check", "signature_inside_documento", "uri_syntax", "unique_id",
           "key_size"}


def codes_of(res) -> set:
    return {i.code for i in res.docs[0].issues}


class GenuineDocuments(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pki = TestPki.create()

    def test_every_document_shape_verifies_with_both_algorithms(self):
        for alg in (RSA_SHA1, RSA_SHA256):
            for seed in range(12):  # two of every type in the mix (33, 33, 34, 39, 56, 61)
                with self.subTest(alg=alg[-9:], seed=seed):
                    xml = build_signed([doc_for(seed)], self.pki, sig_alg=alg)
                    res = check_xml(xml, today=TODAY, trust=self.pki.trust())
                    self.assertEqual(res.docs[0].verdict, "CONSISTENT")
                    self.assertTrue({OK_SIG, OK_TED} <= codes_of(res))

    def test_without_trust_anchors_nothing_is_claimed(self):
        res = check_xml(build_signed([doc_for(0)], self.pki), today=TODAY)
        c = codes_of(res)
        self.assertTrue({NOT_SIG, NOT_TED} <= c)
        self.assertFalse({OK_SIG, OK_TED} & c)

    def test_success_code_names_the_test_key(self):
        self.assertIn("TEST_KEY", OK_SIG)
        self.assertIn("TEST_KEY", OK_TED)
        self.assertNotEqual(OK_SIG, NOT_SIG)

    def test_a_batch_verifies_each_document_on_its_own(self):
        docs = [doc_for(i) for i in (0, 2, 4, 5)]
        res = check_xml(build_signed(docs, self.pki), today=TODAY, trust=self.pki.trust())
        self.assertEqual(len(res.docs), 4)
        for d in res.docs:
            self.assertTrue({OK_SIG, OK_TED} <= {i.code for i in d.issues})

    def test_trust_anchors_round_trip_through_public_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.pki.export_trust(tmp)
            names = sorted(p.name for p in Path(tmp).iterdir())
            self.assertEqual(names, ["ca.pem", "caf_authority.pem"])
            for p in Path(tmp).iterdir():  # only public material is ever written
                self.assertNotIn(b"PRIVATE", p.read_bytes())
            res = check_xml(build_signed([doc_for(0)], self.pki), today=TODAY, trust=sig.load_trust(tmp))
            self.assertIn(OK_SIG, codes_of(res))

    def test_unsigned_document_is_still_reported_missing(self):
        d = doc_for(0).with_(has_signature=False)
        res = check_xml(build_signed([d], self.pki), today=TODAY, trust=self.pki.trust())
        self.assertIn("SIGNATURE_MISSING", codes_of(res))


class AttackCorpus(unittest.TestCase):
    """Every named attack, against one document of each printed shape: none may be accepted, each must raise one of
    the codes it is meant to raise."""

    @classmethod
    def setUpClass(cls):
        cls.ctxs = [new_ctx(s) for s in SEEDS]

    def test_corpus_is_broad_enough(self):
        self.assertGreaterEqual(len(ATTACKS), 40)
        self.assertGreaterEqual(len({a.family for a in ATTACKS}), 8)
        self.assertEqual(len({a.name for a in ATTACKS}), len(ATTACKS))

    def test_no_attack_is_accepted_and_each_raises_its_code(self):
        for ctx in self.ctxs:
            for a in ATTACKS:
                with self.subTest(attack=a.name, tipo=ctx.victim.tipo):
                    issues, accepted, raised = run_attack(ctx, a)
                    self.assertFalse(accepted, f"{a.name} was accepted")
                    self.assertTrue(raised, f"{a.name}: wanted {sorted(a.expect)}, got "
                                            f"{sorted(i.code for i in issues if i.severity == 'error')}")

    def test_the_pipeline_verdict_is_review_for_every_attack(self):
        ctx = self.ctxs[0]
        for a in ATTACKS:
            with self.subTest(attack=a.name):
                xml, trust, idx = a.build(ctx)
                res = check_xml(xml, today=TODAY, trust=trust or ctx.pki.trust())
                self.assertEqual(res.status, "checked")
                self.assertEqual(res.docs[idx].verdict, "REVIEW")

    def test_attacks_start_from_a_genuine_document(self):
        for ctx in self.ctxs:
            res = check_xml(ctx.signed, today=TODAY, trust=ctx.pki.trust())
            self.assertEqual(res.docs[0].verdict, "CONSISTENT")


class MutationAnalysis(unittest.TestCase):
    """Switch each defence off: the attacks that then get through show it is needed. Defences that are layered are
    listed too: removing one leaves another catching the same attack, which is a finding, not a failure."""

    @classmethod
    def setUpClass(cls):
        cls.ctx = new_ctx(0)

    def leaked(self, name: str) -> set:
        out = set()
        with sig.disabled(name):
            for a in ATTACKS:
                try:
                    _, accepted, _ = run_attack(self.ctx, a)
                except Exception:
                    accepted = False
                if accepted:
                    out.add(a.name)
        return out

    def test_the_two_sets_cover_every_defence(self):
        self.assertEqual(NECESSARY | LAYERED, set(sig.DEFENCES))
        self.assertFalse(NECESSARY & LAYERED)

    def test_each_necessary_defence_matters(self):
        for name in sorted(NECESSARY):
            with self.subTest(defence=name):
                self.assertTrue(self.leaked(name), f"disabling {name} let nothing through: it is layered, not necessary")

    def test_layered_defences_are_covered_by_another_layer(self):
        for name in sorted(LAYERED):
            with self.subTest(defence=name):
                self.assertFalse(self.leaked(name), f"disabling {name} now lets an attack through: move it to NECESSARY")

    def test_switch_is_restored(self):
        with sig.disabled("digest_check"):
            self.assertFalse(sig._on("digest_check"))
        self.assertTrue(sig._on("digest_check"))
        _, accepted, _ = run_attack(self.ctx, ATTACKS[0])
        self.assertFalse(accepted)


class ParserAndFormat(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pki = TestPki.create()
        cls.xml = build_signed([doc_for(0)], cls.pki)

    def verify(self, root):
        raw = etree.tostring(root, encoding="ISO-8859-1", xml_declaration=True)
        return check_xml(raw, today=TODAY, trust=self.pki.trust())

    def test_a_comment_inside_a_signed_value_is_inert(self):
        root = sig.lxml_parse(self.xml)
        total = root.xpath("//*[local-name()='MntTotal']")[0]
        txt = total.text
        total.text = txt[:2]
        total.append(etree.Comment("x"))
        total[0].tail = txt[2:]
        res = self.verify(root)
        # the validator and the signature saw the same number, so nothing is lost or smuggled
        self.assertIn(OK_SIG, codes_of(res))
        self.assertEqual(res.docs[0].dte.total, int(txt))

    def test_pretty_printing_a_signed_document_breaks_it(self):
        root = etree.fromstring(self.xml)
        etree.indent(root, space="  ")
        res = self.verify(root)
        self.assertIn("SIGNATURE_INVALID", codes_of(res))

    def test_accented_names_survive_the_encoding_round_trip(self):
        d = doc_for(0).with_(rzn_receptor="ESTUDIO ÑANDÚ PEÑA", rzn_emisor="INGENIERÍA MAIPÚ")
        res = check_xml(build_signed([d], self.pki), today=TODAY, trust=self.pki.trust())
        self.assertIn(OK_SIG, codes_of(res))

    def test_the_second_parser_does_not_expand_entities(self):
        hostile = (b'<?xml version="1.0"?><!DOCTYPE r [<!ENTITY x "EXPANDED_SECRET">]><r>&x;</r>')
        root = sig.lxml_parse(hostile)
        self.assertNotIn(b"EXPANDED_SECRET", etree.tostring(root))

    def test_hostile_xml_is_refused_before_any_signature_work(self):
        for name, payload in hostile_payloads().items():
            with self.subTest(payload=name):
                res = check_xml(payload, today=TODAY, trust=self.pki.trust())
                self.assertEqual(res.status, "REJECTED_UNSAFE")

    def test_garbage_after_the_gate_is_rejected_not_crashed(self):
        res = check_xml(b"<EnvioDTE><DTE><Documento ID='x'/></DTE></EnvioDTE>", today=TODAY, trust=self.pki.trust())
        self.assertEqual(res.status, "checked")
        self.assertEqual(res.docs[0].verdict, "REVIEW")

    def test_signature_checks_use_the_document_the_validator_read(self):
        # the validator reads the first Documento child; the verifier must refuse when there are two
        root = sig.lxml_parse(self.xml)
        dte = root.xpath("//*[local-name()='DTE']")[0]
        dte.insert(0, deepcopy(dte.xpath("./*[local-name()='Documento']")[0]))
        self.assertIn("SIGNATURE_STRUCTURE_REJECTED", codes_of(self.verify(root)))


@unittest.skipUnless(HAVE_SIGNXML, "SKIPPED: signxml not installed (optional interoperability check; the CI job 'extras' runs it)")
class Interoperability(unittest.TestCase):
    """An independent implementation (signxml) must agree with ours in both directions."""

    @classmethod
    def setUpClass(cls):
        cls.pki = TestPki.create()

    def test_signxml_verifies_what_we_sign(self):
        import datetime as dt
        import tempfile as tf
        from cryptography.hazmat.primitives import serialization
        from signxml import SignatureConfiguration, XMLVerifier
        from signxml.algorithms import DigestAlgorithm, SignatureMethod
        with tf.NamedTemporaryFile(suffix=".pem", delete=False) as f:
            f.write(self.pki.ca_cert.public_bytes(serialization.Encoding.PEM))
        cfg = SignatureConfiguration(
            require_x509=True, location=".//{*}DTE/", expect_references=1,
            signature_methods=frozenset({SignatureMethod.RSA_SHA1, SignatureMethod.RSA_SHA256}),
            digest_algorithms=frozenset({DigestAlgorithm.SHA1, DigestAlgorithm.SHA256}),
            verification_time=dt.datetime(2026, 6, 30, 12, tzinfo=dt.timezone.utc))
        try:
            for alg in (RSA_SHA1, RSA_SHA256):
                for seed in (0, 2, 4):
                    with self.subTest(alg=alg[-9:], seed=seed):
                        root = sig.lxml_parse(build_signed([doc_for(seed)], self.pki, sig_alg=alg))
                        r = XMLVerifier().verify(root, ca_pem_file=f.name, expect_config=cfg, id_attribute="ID",
                                                 validate_schema=False)
                        self.assertTrue(r.signed_xml.get("ID").startswith("F"))
        finally:
            Path(f.name).unlink(missing_ok=True)

    def test_we_verify_what_signxml_signs(self):
        from cryptography.hazmat.primitives import serialization
        from signxml import XMLSigner, methods
        from signxml.algorithms import CanonicalizationMethod, DigestAlgorithm, SignatureMethod
        from dtedoc.sig import _kids, _local
        from dtedoc.testpki import sign_envelope
        from dtedoc.xmlio import build_envio
        key = self.pki.signer.key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                                serialization.NoEncryption())
        cert = self.pki.signer.cert.public_bytes(serialization.Encoding.PEM)
        for seed in (0, 2, 5):
            with self.subTest(seed=seed):
                root = sig.lxml_parse(sign_envelope(build_envio([doc_for(seed)]), self.pki))
                dte = [e for e in root.iter() if isinstance(e.tag, str) and _local(e) == "DTE"][0]
                doc = _kids(dte, "Documento")[0]
                dte.remove(_kids(dte, "Signature")[0])
                # signxml refuses SHA-1 for signing, and exclusive c14n is the form that does not depend on the
                # namespaces the Signature inherits once it is moved into the envelope
                s = XMLSigner(method=methods.detached, signature_algorithm=SignatureMethod.RSA_SHA256,
                              digest_algorithm=DigestAlgorithm.SHA256,
                              c14n_algorithm=CanonicalizationMethod.EXCLUSIVE_XML_CANONICALIZATION_1_0)
                dte.append(s.sign(doc, key=key, cert=cert, reference_uri="#" + doc.get("ID"), id_attribute="ID"))
                raw = etree.tostring(root, encoding="ISO-8859-1", xml_declaration=True)
                res = check_xml(raw, today=TODAY, trust=self.pki.trust())
                self.assertIn(OK_SIG, codes_of(res))
                self.assertEqual(res.docs[0].verdict, "CONSISTENT")


class CommandLine(unittest.TestCase):
    def run_cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = main(list(argv))
        return rc, out.getvalue()

    def test_sign_demo_then_validate_with_and_without_trust(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(self.run_cli("sign-demo", "--out", tmp)[0], 0)
            ok, bad, trust = (str(Path(tmp) / n) for n in ("firmado_ok.xml", "firmado_total_adulterado.xml", "trust"))
            self.assertFalse(list(Path(tmp).rglob("*.key")))
            for p in Path(tmp).rglob("*"):
                if p.is_file():
                    self.assertNotIn(b"PRIVATE KEY", p.read_bytes())
            rc, out = self.run_cli("validate", "--trust", trust, ok)
            self.assertEqual(rc, 0)
            self.assertIn(OK_SIG, out)
            rc, out = self.run_cli("validate", "--trust", trust, bad)
            self.assertEqual(rc, 1)
            self.assertIn("SIGNATURE_INVALID", out)
            rc, out = self.run_cli("validate", ok)
            self.assertEqual(rc, 0)
            self.assertIn(NOT_SIG, out)
            self.assertNotIn(OK_SIG, out)


if __name__ == "__main__":
    unittest.main()
