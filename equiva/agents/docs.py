"""Document helpers shared by product agents: page text with page numbers, page images, citation checks."""
from __future__ import annotations

import hashlib
import os
import re
from pathlib import Path

import pymupdf

from equiva.config import REPO_ROOT

# Documents are read only from these folders. MCP tools take file paths from the calling agent, so without this
# a caller (or a prompt-injected agent) could make Equiva read any file on the machine and send it to the model.
# Extra folders for your own documents: EQUIVA_DOC_ROOTS (separated by os.pathsep, i.e. ';' on Windows).
ALLOWED_SUFFIXES = {".pdf", ".png", ".jpg", ".jpeg", ".json"}


def allowed_roots() -> list[Path]:
    extra = [Path(p).expanduser() for p in os.environ.get("EQUIVA_DOC_ROOTS", "").split(os.pathsep) if p.strip()]
    return [r.resolve() for r in (REPO_ROOT / "data", REPO_ROOT / "uploads", *extra)]


class DocumentAccessDenied(PermissionError):
    """The path is outside the allowed document folders or is not a supported document type."""


def resolve(path: str | Path) -> Path:
    p = Path(path)
    p = (p if p.is_absolute() else REPO_ROOT / p).resolve()   # resolve() collapses '..' and follows links
    if p.suffix.lower() not in ALLOWED_SUFFIXES:
        raise DocumentAccessDenied(f"unsupported document type '{p.suffix}' (allowed: PDF, PNG, JPG, JSON)")
    if not any(p.is_relative_to(r) for r in allowed_roots()):
        raise DocumentAccessDenied("document path is outside the allowed folders (data/, uploads/, EQUIVA_DOC_ROOTS)")
    return p


def page_texts(path: str | Path) -> list[tuple[int, str]]:
    """[(1-based page number, text)]"""
    with pymupdf.open(resolve(path)) as doc:
        return [(i + 1, page.get_text()) for i, page in enumerate(doc)]


def page_png(path: str | Path, page: int, zoom: float = 1.6) -> bytes:
    with pymupdf.open(resolve(path)) as doc:
        pix = doc[page - 1].get_pixmap(matrix=pymupdf.Matrix(zoom, zoom))
        return pix.tobytes("png")


def sha256(path: str | Path) -> str:
    return hashlib.sha256(resolve(path).read_bytes()).hexdigest()


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip().lower()


def excerpt_on_page(excerpt: str | None, pages: list[tuple[int, str]], page: int | None) -> tuple[bool, int | None]:
    """Citation verification: does the quoted excerpt really occur in the document?
    Returns (found, page_where_found). Checks the cited page first, then all pages. Allows the excerpt to be
    a prefix/substring after whitespace normalisation (LLMs sometimes trim)."""
    if not excerpt:
        return False, None
    ex = _norm(excerpt)
    if len(ex) < 6:
        # A short quote ("460 V", "3 ph", "60 Hz") is verified only on the page it cites, and only as a whole
        # match: "60 Hz" inside "460V60Hz" or "3 ph" inside "13 ph" does not count.
        if len(ex) < 3 or page is None:
            return False, None
        rx = re.compile(r"(?<![\w.])" + re.escape(ex) + r"(?!\w)")
        for pno, text in pages:
            if pno == page and rx.search(_norm(text)):
                return True, pno
        return False, None
    ordered = sorted(pages, key=lambda p: 0 if p[0] == page else 1)
    for pno, text in ordered:
        t = _norm(text)
        if ex in t:
            return True, pno
        # tolerate small trims: accept if the first 40 chars match somewhere, but only when every number in the
        # quote also appears, in the same order, in the text that follows. A tail with "100 kA" where the page
        # says "65 kA" is not verified.
        if len(ex) > 40:
            i = t.find(ex[:40])
            while i != -1:
                if _numbers_in_order(ex, t[i:i + len(ex) + 40]):
                    return True, pno
                i = t.find(ex[:40], i + 1)
    return False, None


_QNUM = re.compile(r"(?<![\d.])(-)?(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)\s*(°\s*[cf]\b|deg\s*[cf]\b|[a-z]+)?",
                   re.IGNORECASE)
# unit -> (quantity, factor to the base unit). Temperature is handled separately (affine).
_UNITS = {"bar": ("p", 100.0), "kpa": ("p", 1.0), "mpa": ("p", 1000.0), "psi": ("p", 6.894757293168),
          "psig": ("p", 6.894757293168), "m": ("h", 1.0), "ft": ("h", 0.3048), "kg": ("w", 1.0),
          "lb": ("w", 0.45359237), "lbs": ("w", 0.45359237), "kw": ("pw", 1.0), "hp": ("pw", 0.745699872),
          "bhp": ("pw", 0.745699872), "mm": ("d", 1.0), "in": ("d", 25.4)}


def _to_base(num: float, unit: str | None) -> tuple[str, float] | None:
    u = (unit or "").lower().replace("°", "").replace("deg", "").replace(" ", "").strip()
    if u in ("c", "f"):
        return "t", num if u == "c" else (num - 32) * 5 / 9
    return (_UNITS[u][0], num * _UNITS[u][1]) if u in _UNITS else None


def value_in_quote(value: float | None, unit: str | None, excerpt: str | None) -> bool:
    """Does the number extracted from a quote actually appear in it? Either as written ("-10" in "-10 to 90 degC")
    or as the same quantity in another unit (1600 kPa from "16 bar", within 0.5 %). A real quote with a wrong
    number taken from it fails. No number extracted -> nothing to check (True)."""
    if value is None:
        return True
    if not excerpt:
        return False
    target = _to_base(value, unit)
    for m in _QNUM.finditer(excerpt):
        pre = excerpt[max(0, m.start() - 1):m.start()]
        n = float(m.group(2).replace(",", ""))
        if m.group(1) and (pre == "" or pre in " (:=;/"):
            n = -n                                    # a sign, not a range dash as in "10-90"
        if abs(n - value) <= 1e-9 * max(1.0, abs(value)):
            return True
        if target is not None:
            got = _to_base(n, m.group(3))
            if got is not None and got[0] == target[0] and abs(got[1] - target[1]) <= max(0.005 * abs(target[1]), 1e-6):
                return True
    return False


_NUM = re.compile(r"\d+(?:[.,]\d+)*")


def _numbers_in_order(excerpt: str, window: str) -> bool:
    """Every number token of `excerpt` occurs as a whole token in `window`, in the same order."""
    have = iter(_NUM.findall(window))
    return all(any(n == h for h in have) for n in _NUM.findall(excerpt))
