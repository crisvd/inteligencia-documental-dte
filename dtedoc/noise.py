"""SIMULATED scan noise applied to the PDF's text layer.

No OCR engine is installed in this environment, so real OCR was NOT exercised. This module damages clean text the
way OCR commonly does (look-alike characters, lost separators, dropped or glued lines). Results measured with it
say how an extractor copes with *this* damage model; they do not predict accuracy on real scans.
"""
from __future__ import annotations

import random
import re
import unicodedata

# level -> knobs
LEVELS = {
    0: dict(conf=0.0, sep=0.0, label=0.0, accents=False, colon=0.0, lower=0.0, swap=0.0, drop=0.0, glue=0.0),
    1: dict(conf=0.02, sep=0.0, label=0.0, accents=False, colon=0.0, lower=0.0, swap=0.0, drop=0.0, glue=0.0),
    2: dict(conf=0.05, sep=0.30, label=0.04, accents=True, colon=0.30, lower=0.10, swap=0.0, drop=0.0, glue=0.0),
    3: dict(conf=0.08, sep=0.40, label=0.06, accents=True, colon=0.40, lower=0.15, swap=0.012, drop=0.06, glue=0.06),
}
DIGIT_TO_LETTER = {"0": "O", "1": "l", "5": "S", "8": "B"}
LETTER_TO_DIGIT = {"O": "0", "I": "1", "l": "1"}
DIGIT_SWAP = {"6": "8", "8": "3", "3": "8", "1": "7", "7": "1", "5": "6", "0": "8"}


def _strip_accents(s: str) -> str:
    return "".join(ch for ch in unicodedata.normalize("NFKD", s) if not unicodedata.combining(ch))


def add_noise(text: str, level: int, seed: int) -> str:
    k = LEVELS[level]
    if level == 0:
        return text
    rng = random.Random(seed)
    lines = text.split("\n")
    out: list[str] = []
    for line in lines:
        if not line.strip():
            continue
        if rng.random() < k["drop"]:
            continue
        if k["accents"]:
            line = _strip_accents(line)

        def digit_run(m: re.Match) -> str:
            chars = []
            for ch in m.group(0):
                if ch.isdigit():
                    if rng.random() < k["swap"] and ch in DIGIT_SWAP:
                        ch = DIGIT_SWAP[ch]
                    elif rng.random() < k["conf"] and ch in DIGIT_TO_LETTER:
                        ch = DIGIT_TO_LETTER[ch]
                elif ch == "." and rng.random() < k["sep"]:
                    ch = rng.choice([",", " ", ""])
                chars.append(ch)
            return "".join(chars)

        line = re.sub(r"\d[\d.]*", digit_run, line)
        if k["label"]:
            line = re.sub(r"[A-Za-z]+", lambda m: "".join(
                LETTER_TO_DIGIT[c] if c in LETTER_TO_DIGIT and rng.random() < k["label"] else c for c in m.group(0)), line)
        if rng.random() < k["colon"]:
            line = line.replace(": ", ":")
        if rng.random() < k["lower"]:
            line = line.lower()
        out.append(line)
    if k["glue"]:
        merged: list[str] = []
        for line in out:
            if merged and rng.random() < k["glue"]:
                merged[-1] = merged[-1] + " " + line
            else:
                merged.append(line)
        out = merged
    return "\n".join(out)
