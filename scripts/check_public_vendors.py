"""Re-check every quote in data/vendors_public.json against its live page (network; not part of the tests).

usage: python scripts/check_public_vendors.py            # report only
       python scripts/check_public_vendors.py --update   # also record quote_check / page_sha256 / checked_on

For each record it downloads the URL, turns HTML (or a PDF) into plain text, normalises whitespace and typographic
quotes, and checks that the record's quote appears verbatim. A site that refuses scripted downloads is reported as
`blocked`; the record keeps `quote_check: "fetch_tool"` (the quote was read through an interactive web-fetch tool,
not machine-checked) and says so wherever it is shown. Nothing here invents or edits a quote.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import html
import io
import json
import re
import sys
import urllib.request
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "vendors_public.json"
UA = "Mozilla/5.0 (compatible; EquivaQuoteCheck/1.0; +https://github.com/mahakgadia2/kaya-hackathon)"


class _Text(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts, self._skip = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "noscript"):
            self._skip += 1

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript") and self._skip:
            self._skip -= 1

    def handle_data(self, d):
        if not self._skip:
            self.parts.append(d)


def norm(s: str) -> str:
    s = html.unescape(s)
    for a, b in (("’", "'"), ("‘", "'"), ("“", '"'), ("”", '"'), ("–", "-"), ("—", "-"), ("\xa0", " ")):
        s = s.replace(a, b)
    return re.sub(r"\s+", " ", s).strip().lower()


def page_text(url: str) -> tuple[str, bytes]:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html,application/pdf;q=0.9,*/*;q=0.8"})
    with urllib.request.urlopen(req, timeout=30) as r:
        raw = r.read()
        ctype = r.headers.get("Content-Type", "")
    if "pdf" in ctype or url.lower().endswith(".pdf"):
        import pymupdf
        doc = pymupdf.open(stream=io.BytesIO(raw), filetype="pdf")
        return " ".join(p.get_text() for p in doc), raw
    p = _Text()
    p.feed(raw.decode("utf-8", errors="replace"))
    return " ".join(p.parts), raw


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--update", action="store_true")
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    data = json.loads(DATA.read_text(encoding="utf-8"))
    today = dt.date.today().isoformat()
    ok = 0
    for v in data["vendors"]:
        try:
            text, raw = page_text(v["url"])
            found = norm(v["quote"]) in norm(text)
            status = "found" if found else "NOT FOUND"
            if a.update and found:
                v.update(quote_check="script", page_sha256=hashlib.sha256(raw).hexdigest(), checked_on=today)
            ok += found
        except Exception as e:  # noqa: BLE001  (blocked sites, timeouts)
            status = f"blocked ({type(e).__name__}: {str(e)[:60]})"
        print(f"{status:<40} {v['name']}  {v['url']}")
    print(f"\n{ok} of {len(data['vendors'])} quotes found on their live page by this script")
    if a.update:
        DATA.write_bytes((json.dumps(data, indent=1, ensure_ascii=False) + "\n").encode("utf-8"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
