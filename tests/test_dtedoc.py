import contextlib
import io
import random
import tempfile
import unittest
import warnings
from datetime import date
from pathlib import Path

warnings.filterwarnings("ignore")

from dtedoc import evals  # noqa: E402
from dtedoc.cli import main  # noqa: E402
from dtedoc.corpus import (DEFECTS, TIPO_MIX, TODAY, defective, doc_for, duplicate_batch, gen_clean,  # noqa: E402
                           hostile_payloads, sample_xml_files)
from dtedoc.crosscheck import cross_check, pdf_internal_consistent  # noqa: E402
from dtedoc.model import Dte, Item, truth_fields  # noqa: E402
from dtedoc.noise import LEVELS, add_noise  # noqa: E402
from dtedoc.pdfgen import render_pdf  # noqa: E402
from dtedoc.pdfread import extract_naive, extract_tolerant, pdf_text  # noqa: E402
from dtedoc.pipeline import check_xml  # noqa: E402
from dtedoc.rut import check_digit, format_rut, is_valid_rut, make_rut, normalize_rut  # noqa: E402
from dtedoc.validate import expected_iva, validate  # noqa: E402
from dtedoc.xmlio import XmlUnsafe, build_envio, parse_xml  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


def codes(d: Dte, **kw) -> set:
    return {i.code for i in validate(d, today=TODAY, **kw) if i.severity != "info"}


class RutTests(unittest.TestCase):
    def test_known_check_digits(self):
        self.assertEqual(check_digit(12345678), "5")
        self.assertEqual(check_digit(11111111), "1")
        self.assertEqual(check_digit(66666666), "6")  # the SII generic receiver
        self.assertTrue(is_valid_rut("12.345.678-5"))
        self.assertTrue(is_valid_rut("12345678-5"))

    def test_invalid_and_odd_inputs(self):
        for bad in ("12.345.678-4", "", None, "abc", "1-9", "12.345.678"):
            self.assertFalse(is_valid_rut(bad), bad)
        self.assertEqual(normalize_rut("12.345.678-5"), "12345678-5")
        self.assertEqual(format_rut("12345678-5"), "12.345.678-5")

    def test_k_and_zero_digits(self):
        for body in range(1_000_000, 1_000_400):
            self.assertTrue(is_valid_rut(make_rut(body)))
        digits = {check_digit(b) for b in range(1_000_000, 1_000_400)}
        self.assertIn("K", digits)
        self.assertIn("0", digits)


class XmlTests(unittest.TestCase):
    def test_roundtrip_every_type(self):
        for s in range(len(TIPO_MIX) * 3):
            d = doc_for(s)
            self.assertEqual(parse_xml(build_envio([d]))[0].dte, d)

    def test_iso_8859_1_accents(self):
        d = doc_for(0).with_(rzn_emisor="INGENIERÍA ÑUBLE", items=(Item("Soporte técnico", 1, 1000, 1000),))
        data = build_envio([d.with_(neto=1000, iva=190, total=1190)])
        self.assertIn(b"ISO-8859-1", data[:60])
        self.assertEqual(parse_xml(data)[0].dte.rzn_emisor, "INGENIERÍA ÑUBLE")

    def test_envelope_follows_the_sii_element_names(self):
        text = build_envio([doc_for(0)]).decode("iso-8859-1")
        for tag in ("EnvioDTE", "SetDTE", "Caratula", "Documento", "Encabezado", "IdDoc", "TipoDTE", "FchEmis", "RUTEmisor",
                    "RUTRecep", "MntNeto", "TasaIVA", "MntTotal", "Detalle", "NmbItem", "MontoItem", "TED", "DD", "CAF",
                    "FRMA", "FRMT", "TSTED", "ds:Signature"):
            self.assertIn(tag, text, tag)
        self.assertIn("http://www.sii.cl/SiiDte", text)

    def test_bare_dte_and_multiple_dte(self):
        self.assertEqual(len(parse_xml(duplicate_batch(1))), 2)

    def test_malformed_is_a_rejection_not_a_crash(self):
        for data in (b"", b"<a>", b"not xml", b"<EnvioDTE/>", b"\xff\xfe\x00"):
            self.assertEqual(check_xml(data, today=TODAY).status, "REJECTED_MALFORMED", data)

    def test_garbage_never_raises(self):
        rng = random.Random(0)
        base = build_envio([doc_for(0)])
        for _ in range(200):
            b = bytearray(base)
            for _ in range(rng.randint(1, 8)):
                b[rng.randrange(len(b))] = rng.randrange(256)
            res = check_xml(bytes(b), today=TODAY)
            self.assertIn(res.status, ("checked", "REJECTED_MALFORMED", "REJECTED_UNSAFE"))


class SecurityTests(unittest.TestCase):
    def test_all_hostile_documents_are_refused(self):
        for name, payload in hostile_payloads().items():
            res = check_xml(payload, today=TODAY)
            self.assertEqual(res.status, "REJECTED_UNSAFE", name)

    def test_xxe_does_not_leak_file_contents(self):
        with tempfile.TemporaryDirectory() as td:
            secret = Path(td) / "secret.txt"
            secret.write_text("TOP-SECRET-CONTENT", encoding="utf-8")
            payload = (f'<?xml version="1.0"?><!DOCTYPE r [<!ENTITY x SYSTEM "{secret.as_uri()}">]>'
                       "<EnvioDTE><SetDTE><DTE><Documento><Encabezado><IdDoc><TipoDTE>&x;</TipoDTE></IdDoc>"
                       "</Encabezado></Documento></DTE></SetDTE></EnvioDTE>").encode()
            res = check_xml(payload, today=TODAY)
            self.assertEqual(res.status, "REJECTED_UNSAFE")
            self.assertNotIn("TOP-SECRET", repr(res))

    def test_parse_raises_xmlunsafe(self):
        with self.assertRaises(XmlUnsafe):
            parse_xml(hostile_payloads()["billion_laughs"])


class ValidatorTests(unittest.TestCase):
    def test_clean_documents_pass(self):
        for s in range(60):
            res = check_xml(build_envio([doc_for(s)]), today=TODAY)
            self.assertEqual(res.docs[0].codes, set(), s)
            self.assertEqual(res.docs[0].verdict, "CONSISTENT")

    def test_every_defect_raises_exactly_its_code(self):
        for idx, name in enumerate(DEFECTS):
            for j in range(3):
                d, code = defective(900 + idx * 10 + j, name)
                res = check_xml(build_envio([d]), today=TODAY)
                self.assertEqual(res.docs[0].codes, {code}, name)

    def test_duplicate_folio_flags_the_second_only(self):
        res = check_xml(duplicate_batch(3), today=TODAY)
        self.assertEqual([d.codes for d in res.docs], [set(), {"DUPLICATE_FOLIO"}])

    def test_same_folio_different_type_is_not_a_duplicate(self):
        a = gen_clean(random.Random(1), 33)
        b = gen_clean(random.Random(2), 61).with_(rut_emisor=a.rut_emisor, folio=a.folio)
        seen: set = set()
        self.assertNotIn("DUPLICATE_FOLIO", codes(a, seen=seen))
        self.assertNotIn("DUPLICATE_FOLIO", codes(b, seen=seen))

    def test_iva_rounding_and_tolerance(self):
        self.assertEqual(expected_iva(100), 19)
        self.assertEqual(expected_iva(1), 0)       # 0.19 -> 0
        self.assertEqual(expected_iva(3), 1)       # 0.57 -> 1 (half up)
        self.assertEqual(expected_iva(10_000_000_000), 1_900_000_000)  # no float drift on big amounts
        d = gen_clean(random.Random(5), 33)
        ok = d.with_(iva=d.iva + 1, total=d.total + 1)
        bad = d.with_(iva=d.iva + 2, total=d.total + 2)
        self.assertNotIn("IVA_MISMATCH", codes(ok))
        self.assertIn("IVA_MISMATCH", codes(bad))

    def test_date_boundaries(self):
        d = doc_for(0)
        self.assertEqual(codes(d.with_(fecha=TODAY.isoformat())) & {"DATE_FUTURE", "DATE_INVALID"}, set())
        self.assertIn("DATE_FUTURE", codes(d.with_(fecha="2026-07-01")))
        self.assertIn("DATE_INVALID", codes(d.with_(fecha="2026-02-30")))
        self.assertIn("DATE_INVALID", codes(d.with_(fecha="30-06-2026")))
        self.assertIn("DATE_TOO_OLD", codes(d.with_(fecha="2025-01-01")))

    def test_leap_day(self):
        self.assertNotIn("DATE_INVALID", codes(doc_for(0).with_(fecha="2024-02-29")))
        self.assertIn("DATE_INVALID", codes(doc_for(0).with_(fecha="2026-02-29")))

    def test_negative_amount(self):
        d = doc_for(0)
        self.assertIn("NEGATIVE_AMOUNT", codes(d.with_(total=-5)))

    def test_signature_is_never_reported_as_verified(self):
        issues = validate(doc_for(0), today=TODAY)
        self.assertIn("SIGNATURE_NOT_VERIFIED", {i.code for i in issues})
        self.assertNotIn("SIGNATURE_VERIFIED", {i.code for i in issues})

    def test_boleta_uses_the_generic_receiver(self):
        d = gen_clean(random.Random(9), 39)
        self.assertEqual(d.rut_receptor, "66666666-6")
        self.assertEqual(codes(d), set())


class PdfTests(unittest.TestCase):
    def test_render_is_deterministic(self):
        d = doc_for(4)
        self.assertEqual(render_pdf(d), render_pdf(d))

    def test_clean_extraction_is_exact_for_every_type(self):
        seen_types = set()
        for s in range(30):
            d = doc_for(s)
            seen_types.add(d.tipo)
            text = pdf_text(render_pdf(d))
            truth = truth_fields(d)
            for fn in (extract_tolerant, extract_naive):
                got = fn(text)
                self.assertEqual({k: got[k] for k in truth}, truth, (s, fn.__name__))
        self.assertEqual(seen_types, {33, 34, 39, 56, 61})

    def test_unreadable_is_none_not_zero(self):
        text = pdf_text(render_pdf(doc_for(0)))
        cut = "\n".join(line for line in text.split("\n") if not line.startswith("TOTAL"))
        self.assertIsNone(extract_tolerant(cut)["total"])
        self.assertIsNone(extract_naive(cut)["total"])

    def test_extractor_does_not_repair_amounts_with_arithmetic(self):
        d = doc_for(0)
        edited = pdf_text(render_pdf(d.with_(total=d.total + 7000)))
        self.assertEqual(extract_tolerant(edited)["total"], d.total + 7000)

    def test_rut_repair_needs_a_unique_candidate(self):
        d = doc_for(2)
        text = pdf_text(render_pdf(d))
        # an unambiguous look-alike confusion (O for 0) is read, not guessed
        broken = text.replace("R.U.T.: ", "R.U.T.: ", 1)
        self.assertEqual(extract_tolerant(broken)["rut_emisor"], d.rut_emisor)

    def test_not_a_pdf(self):
        with self.assertRaises(Exception):
            pdf_text(b"definitely not a pdf")


class NoiseTests(unittest.TestCase):
    def test_level_zero_is_identity_and_seeds_reproduce(self):
        text = pdf_text(render_pdf(doc_for(1)))
        self.assertEqual(add_noise(text, 0, 1), text)
        for lv in (1, 2, 3):
            self.assertEqual(add_noise(text, lv, 5), add_noise(text, lv, 5))
        self.assertNotEqual(add_noise(text, 2, 5), text)

    def test_levels_are_ordered_by_damage(self):
        texts = [pdf_text(render_pdf(doc_for(s))) for s in range(20)]
        acc = [sum(extract_naive(add_noise(t, lv, i)) == extract_naive(t) for i, t in enumerate(texts)) for lv in LEVELS]
        self.assertGreaterEqual(acc[0], acc[1])
        self.assertGreaterEqual(acc[1], acc[2])


class CrossCheckTests(unittest.TestCase):
    def test_clean_pair_is_ok_and_total_edit_is_a_mismatch(self):
        d = doc_for(0)
        self.assertEqual(cross_check(d, extract_tolerant(pdf_text(render_pdf(d)))).verdict, "OK")
        tampered = render_pdf(d.with_(total=d.total + 100_000))
        r = cross_check(d, extract_tolerant(pdf_text(tampered)))
        self.assertEqual(r.verdict, "MISMATCH")
        self.assertEqual([m[0] for m in r.mismatched], ["total"])

    def test_a_coherent_edit_passes_pdf_arithmetic_but_not_the_cross_check(self):
        d = doc_for(0)
        neto = d.neto + 50_000
        iva = expected_iva(neto)
        t = d.with_(neto=neto, iva=iva, total=neto + iva)
        vals = extract_tolerant(pdf_text(render_pdf(t)))
        self.assertTrue(pdf_internal_consistent(vals))
        self.assertEqual(cross_check(d, vals).verdict, "MISMATCH")

    def test_unreadable_field_is_review_never_ok(self):
        d = doc_for(0)
        vals = extract_tolerant(pdf_text(render_pdf(d)))
        vals["total"] = None
        self.assertEqual(cross_check(d, vals).verdict, "REVIEW")

    def test_exempt_invoice_compares_exento(self):
        d = next(doc_for(s) for s in range(12) if doc_for(s).tipo == 34)
        t = d.with_(exento=d.exento + 9000, total=d.total + 9000)
        self.assertEqual(cross_check(d, extract_tolerant(pdf_text(render_pdf(t)))).verdict, "MISMATCH")


class EvalAndCliTests(unittest.TestCase):
    def test_sample_files_match_the_generator(self):
        for name, data in sample_xml_files().items():
            self.assertEqual((ROOT / "data" / "sample" / name).read_bytes(), data, name)

    def test_dev_evaluation_meets_the_gates(self):
        with tempfile.TemporaryDirectory() as td:
            old = evals.REPORTS
            evals.REPORTS = Path(td)
            try:
                r = evals.run(evals.DEV)
            finally:
                evals.REPORTS = old
        self.assertEqual(evals.gate(r), [])

    def test_heldout_refuses_a_second_run(self):
        with tempfile.TemporaryDirectory() as td:
            old = evals.REPORTS
            evals.REPORTS = Path(td)
            (Path(td) / "heldout.lock").write_text("run once", encoding="utf-8")
            try:
                with self.assertRaises(SystemExit):
                    evals.run_heldout()
            finally:
                evals.REPORTS = old

    def _run(self, *argv) -> tuple[int, str]:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = main(list(argv))
        return code, out.getvalue()

    def test_cli_validate_exit_codes(self):
        s = ROOT / "data" / "sample"
        self.assertEqual(self._run("validate", str(s / "factura_33_ok.xml"))[0], 0)
        self.assertEqual(self._run("validate", str(s / "factura_33_total_mismatch.xml"))[0], 1)
        code, out = self._run("validate", str(s / "ataque_xxe.xml"))
        self.assertEqual(code, 2)
        self.assertIn("REJECTED_UNSAFE", out)

    def test_cli_crosscheck(self):
        s = ROOT / "data" / "sample"
        self.assertEqual(self._run("crosscheck", str(s / "factura_33_ok.xml"), str(s / "factura_33_ok.pdf"))[0], 0)
        code, out = self._run("crosscheck", str(s / "factura_33_ok.xml"), str(s / "factura_33_pdf_adulterado.pdf"))
        self.assertEqual(code, 1)
        self.assertIn("MISMATCH", out)


if __name__ == "__main__":
    unittest.main()
