"""Turn plain text into LaTeX-safe text. Runs exactly once, at injection."""
from __future__ import annotations

import unicodedata

# Risky Unicode -> ASCII first (OT1 fonts in Jake's template cannot show these).
UNICODE_MAP = {
    "\u2192": "->", "\u2190": "<-", "\u21d2": "=>", "\u2194": "<->",
    "\u2265": ">=", "\u2264": "<=", "\u2260": "!=", "\u00b1": "+/-", "\u00d7": "x",
    "\u2022": "-", "\u00b7": "-", "\u25cf": "-", "\u25aa": "-",
    "\u201c": '"', "\u201d": '"', "\u201e": '"', "\u2018": "'", "\u2019": "'", "\u201a": "'",
    "\u2032": "'", "\u2033": '"',
    "\u2013": "--", "\u2014": "---", "\u2212": "-", "\u2010": "-", "\u2011": "-",
    "\u2026": "...", "\u00a0": " ", "\u2009": " ", "\u200b": "", "\ufeff": "",
    "\u0141": "L", "\u0142": "l", "\u0110": "D", "\u0111": "d", "\u0131": "i",
    "\u0152": "OE", "\u0153": "oe",
    "\u2122": "(TM)", "\u00ae": "(R)", "\u00a9": "(C)", "\u20b9": "INR ", "\u20ac": "EUR ",
}

# Characters with a special meaning to TeX (or that OT1 renders wrongly: < > |).
LATEX_MAP = {
    "\\": r"\textbackslash{}",
    "&": r"\&", "%": r"\%", "$": r"\$", "#": r"\#", "_": r"\_",
    "{": r"\{", "}": r"\}",
    "~": r"\textasciitilde{}", "^": r"\textasciicircum{}",
    "<": r"\textless{}", ">": r"\textgreater{}", "|": r"\textbar{}",
}


def normalize_unicode(text: str) -> str:
    out = []
    for ch in text:
        if ch in UNICODE_MAP:
            out.append(UNICODE_MAP[ch])
        elif ord(ch) < 0x80 or 0xC0 <= ord(ch) <= 0xFF:
            out.append(ch)            # ASCII and Latin-1 letters work with utf8 inputenc
        else:
            out.append(unicodedata.normalize("NFKD", ch).encode("ascii", "ignore").decode())
    return "".join(out)


def escape(text: str) -> str:
    text = normalize_unicode(text)
    text = text.replace("\r", " ").replace("\n", " ").replace("\t", " ")
    return "".join(LATEX_MAP.get(ch, ch) for ch in text)
