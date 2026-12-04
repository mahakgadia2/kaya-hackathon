"""Document helpers shared by product agents: page text with page numbers, page images, citation checks."""
from __future__ import annotations

import hashlib
import re
from pathlib import Path

import pymupdf

from equiva.config import REPO_ROOT


def resolve(path: str | Path) -> Path:
    p = Path(path)
    return p if p.is_absolute() else REPO_ROOT / p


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
        return False, None
    ordered = sorted(pages, key=lambda p: 0 if p[0] == page else 1)
    for pno, text in ordered:
        t = _norm(text)
        if ex in t:
            return True, pno
        # tolerate small trims: accept if the first 40 chars match somewhere
        if len(ex) > 40 and ex[:40] in t:
            return True, pno
    return False, None
