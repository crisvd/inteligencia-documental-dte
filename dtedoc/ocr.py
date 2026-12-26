"""REAL OCR path (optional extra): render the PDF to an image, degrade the IMAGE, run an OCR engine, rebuild lines.

Engine: RapidOCR with its bundled ONNX models (PP-OCR), CPU only, offline. Install with
`pip install -r requirements-ocr.txt`. Without it, everything else in the repository works unchanged.

What this does and does not show. The only template ever OCR-ed is this repository's own synthetic one: one font
(Helvetica), one layout, black text on white, 11 pt. Image degradations (blur, noise, skew, low resolution, JPEG
artefacts) are applied by us to a perfect rendering, so they are not real scanner or phone-camera damage. The
numbers say how this engine plus this extractor cope with that, not how they would cope with real documents.
"""
from __future__ import annotations

import hashlib
import io
import re
from pathlib import Path

CACHE = Path(__file__).resolve().parent.parent / "work" / "ocr_cache"
ENGINE_TAG = "rapidocr-onnxruntime"
STATS = {"calls": 0, "seconds": 0.0}   # engine calls that were NOT served from the cache


def available() -> bool:
    try:
        import rapidocr_onnxruntime  # noqa: F401
        import PIL  # noqa: F401
        import numpy  # noqa: F401
        return True
    except ImportError:
        return False


def engine_version() -> str:
    try:
        from importlib.metadata import version
        return f"{ENGINE_TAG} {version(ENGINE_TAG)}"
    except Exception:
        return ENGINE_TAG


# ------------------------------------------------------------------ rendering and degradation

def render_image(pdf: bytes, dpi: int = 150):
    """Page 1 of the PDF as an RGB PIL image, cropped below its last text block (the lower page is blank paper)."""
    import pymupdf
    from PIL import Image
    with pymupdf.open(stream=pdf, filetype="pdf") as doc:
        page = doc[0]
        blocks = page.get_text("blocks")
        bottom = min(page.rect.height, max((b[3] for b in blocks), default=page.rect.height) + 30)
        clip = pymupdf.Rect(0, 0, page.rect.width, bottom)
        pix = page.get_pixmap(dpi=dpi, clip=clip, alpha=False)
        return Image.frombytes("RGB", (pix.width, pix.height), pix.samples)


def degrade(img, *, blur: float = 0.0, noise: float = 0.0, skew: float = 0.0, jpeg: int = 0, seed: int = 0):
    """Image-level damage, deterministic from `seed`. Order: skew, blur, noise, JPEG (as on a real capture chain)."""
    import numpy as np
    from PIL import Image, ImageFilter
    if skew:
        img = img.rotate(skew, resample=Image.BICUBIC, expand=True, fillcolor=(255, 255, 255))
    if blur:
        img = img.filter(ImageFilter.GaussianBlur(blur))
    if noise:
        rng = np.random.default_rng(seed)
        arr = np.asarray(img, dtype=np.float32)
        arr = arr + rng.normal(0.0, noise, arr.shape[:2])[..., None]
        img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))
    if jpeg:
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=jpeg)
        img = Image.open(io.BytesIO(buf.getvalue())).convert("RGB")
    return img


# ------------------------------------------------------------------ engine and line reconstruction

_ENGINE = None


def _engine():
    global _ENGINE
    if _ENGINE is None:
        from rapidocr_onnxruntime import RapidOCR
        _ENGINE = RapidOCR()
    return _ENGINE


def group_lines(boxes: list) -> str:
    """boxes: [(x0, y0, x1, y1, text)]. Reading order: top to bottom, left to right inside a line.

    Regions whose vertical centres are within 60% of the median region height belong to the same line, which is how
    a label and its amount come back when the engine splits them. Pure function: no engine needed to test it."""
    if not boxes:
        return ""
    heights = sorted(b[3] - b[1] for b in boxes)
    tol = 0.6 * heights[len(heights) // 2]
    rows: list[list] = []
    for b in sorted(boxes, key=lambda b: (b[1] + b[3]) / 2):
        cy = (b[1] + b[3]) / 2
        if rows and abs(cy - rows[-1][0]) <= tol:
            rows[-1][1].append(b)
            rows[-1][0] = (rows[-1][0] * (len(rows[-1][1]) - 1) + cy) / len(rows[-1][1])
        else:
            rows.append([cy, [b]])
    return "\n".join(" ".join(t[4] for t in sorted(r[1], key=lambda t: t[0])) for r in rows)


def ocr_text(img, *, use_cache: bool = True) -> tuple[str, float]:
    """(text, mean confidence). Cached on disk by image content so reruns that only change the extractor are free."""
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    key = hashlib.sha256(engine_version().encode() + buf.getvalue()).hexdigest()
    f = CACHE / f"{key}.txt"
    if use_cache and f.exists():
        head, _, body = f.read_text(encoding="utf-8").partition("\n")
        return body, float(head)
    import time
    import numpy as np
    t0 = time.perf_counter()
    res, _ = _engine()(np.asarray(img))
    STATS["calls"] += 1
    STATS["seconds"] += time.perf_counter() - t0
    boxes = []
    conf = []
    for box, text, score in res or []:
        xs, ys = [p[0] for p in box], [p[1] for p in box]
        boxes.append((min(xs), min(ys), max(xs), max(ys), text))
        conf.append(float(score))
    text = group_lines(boxes)
    mean = sum(conf) / len(conf) if conf else 0.0
    if use_cache:
        CACHE.mkdir(parents=True, exist_ok=True)
        f.write_text(f"{mean:.4f}\n{text}", encoding="utf-8")
    return text, mean


# ------------------------------------------------------------------ OCR-specific text repair (a thin adapter in front of the extractor)

_CAMEL = re.compile(r"(?<=[a-z])(?=[A-Z])")
_DOLLAR = re.compile(r"\s*\$\s*(?=\d)")
# "27deFebrerode2026": the engine often glues the words of the issue date to the digits. Only the spacing is restored.
_DATE = re.compile(r"(\d{1,2})\s*[dD][eE]\s*([A-Za-zñÑáéíóúÁÉÍÓÚ]{3,10}?)\s*[dD][eE]\s*(\d{4})")


def adapt(text: str) -> str:
    """Repair what real OCR does that the simulated noise never did: glued words ("MontoNeto"), "$" stuck to the
    digits, and a degree sign read as the letter "o" in "N°". It never touches a digit and never uses arithmetic
    between fields, so it cannot hide an edited amount. The extractor itself (pdfread.py) is unchanged."""
    out = []
    for line in text.split("\n"):
        line = _CAMEL.sub(" ", line)
        line = _DOLLAR.sub(" $ ", line).lstrip()
        if re.match(r"\s*fecha", line, re.I):
            line = _DATE.sub(r"\1 de \2 de \3", line)
        line = re.sub(r"^\s*N[oO](?=\s*\d)", "N°", line)
        out.append(line)
    return "\n".join(out)
