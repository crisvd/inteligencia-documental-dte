"""OCR path. The pure functions (line grouping, the text adapter) always run; tests that need the OCR engine are
skipped with a clear marker when the optional extra is not installed (`pip install -r requirements-ocr.txt`)."""
import random
import re
import unittest
import warnings

warnings.filterwarnings("ignore")

from dtedoc import ocr  # noqa: E402
from dtedoc.corpus import doc_for  # noqa: E402
from dtedoc.crosscheck import cross_check  # noqa: E402
from dtedoc.evals import tamper  # noqa: E402
from dtedoc.model import truth_fields  # noqa: E402
from dtedoc.pdfgen import render_pdf  # noqa: E402
from dtedoc.pdfread import extract_tolerant  # noqa: E402

HAVE_OCR = ocr.available()
NEED_OCR = unittest.skipUnless(HAVE_OCR, "SKIPPED: OCR extra not installed (pip install -r requirements-ocr.txt); "
                                         "the CI job 'extras' runs these")


class GroupLines(unittest.TestCase):
    def test_label_and_amount_split_by_the_engine_rejoin_in_reading_order(self):
        boxes = [(300, 101, 380, 121, "641.767"), (50, 100, 120, 120, "TOTAL $"), (50, 40, 200, 60, "IVA $ 100")]
        self.assertEqual(ocr.group_lines(boxes), "IVA $ 100\nTOTAL $ 641.767")

    def test_separate_lines_stay_separate(self):
        boxes = [(50, 10, 100, 30, "a"), (50, 50, 100, 70, "b"), (50, 90, 100, 110, "c")]
        self.assertEqual(ocr.group_lines(boxes), "a\nb\nc")

    def test_empty_page(self):
        self.assertEqual(ocr.group_lines([]), "")


class Adapter(unittest.TestCase):
    def test_glued_words_and_dollar_are_spaced(self):
        out = ocr.adapt("MontoNeto$539.300\nIVA (19%) $102.467")
        self.assertIn("Monto Neto $ 539.300", out)
        self.assertIn("$ 102.467", out)

    def test_glued_date_is_repaired_and_read(self):
        for glued, iso in (("Fecha Emision:13deAbril de2026", "2026-04-13"), ("FechaEmision:17deMayode2026", "2026-05-17"),
                           ("FechaEmision:27deFebrerode2026", "2026-02-27"), ("FechaEmision:3deDiciembrede2025", "2025-12-03")):
            with self.subTest(glued):
                self.assertEqual(extract_tolerant(ocr.adapt(glued))["fecha"], iso)

    def test_adapter_never_changes_a_digit(self):
        rng = random.Random(7)
        for _ in range(300):
            line = "".join(rng.choice("0123456789$.,: deMonoNetIVATOLFechaNo°") for _ in range(rng.randint(5, 40)))
            digits = lambda s: re.sub(r"\D", "", s)  # noqa: E731
            self.assertEqual(digits(ocr.adapt(line)), digits(line))

    def test_adapter_cannot_hide_an_edited_amount(self):
        d = doc_for(0)
        from dtedoc.pdfread import pdf_text
        text = pdf_text(render_pdf(d.with_(total=d.total + 250_000)))
        got = extract_tolerant(ocr.adapt(text))
        self.assertEqual(cross_check(d, got).verdict, "MISMATCH")

    def test_adapter_leaves_clean_text_readable_exactly_as_before(self):
        from dtedoc.pdfread import pdf_text
        for s in (0, 1, 2, 3, 4, 5):
            text = pdf_text(render_pdf(doc_for(s)))
            self.assertEqual(extract_tolerant(ocr.adapt(text)), extract_tolerant(text))


@NEED_OCR
class Degradations(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.img = ocr.render_image(render_pdf(doc_for(0)), 100)

    def test_no_damage_is_the_identity(self):
        self.assertEqual(ocr.degrade(self.img).tobytes(), self.img.tobytes())

    def test_each_damage_changes_the_image_and_is_deterministic(self):
        for kw in (dict(blur=1.4), dict(noise=20.0, seed=3), dict(skew=2.0), dict(jpeg=15)):
            with self.subTest(kw):
                a, b = ocr.degrade(self.img, **kw), ocr.degrade(self.img, **kw)
                self.assertEqual(a.tobytes(), b.tobytes())
                self.assertNotEqual(a.tobytes(), self.img.tobytes())

    def test_noise_depends_on_the_seed(self):
        self.assertNotEqual(ocr.degrade(self.img, noise=20, seed=1).tobytes(), ocr.degrade(self.img, noise=20, seed=2).tobytes())

    def test_page_is_cropped_below_the_last_text_block(self):
        self.assertLess(self.img.size[1], 100 * 11.69 * 0.75)


@NEED_OCR
class RealOcr(unittest.TestCase):
    def test_clean_pages_of_each_printed_shape_are_read(self):
        for seed in (0, 2, 3, 5):  # 33, 34, 39, 61
            with self.subTest(seed=seed):
                d = doc_for(seed)
                text, conf = ocr.ocr_text(ocr.render_image(render_pdf(d), 150))
                self.assertGreater(conf, 0.8)
                got = extract_tolerant(ocr.adapt(text))
                truth = truth_fields(d)
                right = sum(got[k] == v for k, v in truth.items())
                self.assertGreaterEqual(right / len(truth), 0.85, f"{got} vs {truth}")

    def test_an_edited_total_is_caught_through_real_ocr(self):
        for seed in (0, 2, 5):
            with self.subTest(seed=seed):
                d = doc_for(seed)
                edited = render_pdf(tamper(d, "total", random.Random(seed)))
                text, _ = ocr.ocr_text(ocr.render_image(edited, 150))
                self.assertNotEqual(cross_check(d, extract_tolerant(ocr.adapt(text))).verdict, "OK")

    def test_engine_version_is_reported(self):
        self.assertIn("rapidocr", ocr.engine_version())


if __name__ == "__main__":
    unittest.main()
