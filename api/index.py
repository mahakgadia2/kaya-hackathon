"""Vercel entry point: serves the same FastAPI app as Render (equiva.api.main:app), key-free.

Vercel's file system is read-only except /tmp, so the SQLite demo database lives in /tmp and is seeded with the
synthetic demo case on a cold start (as Render's start command does with scripts/reset_demo.py), with fixed record
ids so every instance agrees on them. Steps you take are stored per instance and reset when Vercel recycles it, so
a long walk-through is steadier on the Render site. Uploading your own files needs a writable uploads/ folder, so use the
Render site or a local run for that. No API key is set: language steps replay recorded outputs or run in labelled
FIXTURE mode.
"""
import os
import sys
from pathlib import Path

os.environ.setdefault("EQUIVA_DB", "/tmp/equiva.db")
os.environ.setdefault("GEMINI_MODEL", "gemini-2.5-flash")   # selects which recorded outputs replay (no key is set)
for _v in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS"):
    os.environ.setdefault(_v, "1")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def _seed_demo() -> None:
    """Seed the demo case with fixed record ids. Each Vercel instance seeds its own /tmp database, and a page served
    by one instance may send its next request to another; with the same ids on every instance, the ids the page
    holds exist everywhere. Only the arbitrary ids are fixed; nothing about the demo's content changes."""
    import random
    import uuid
    from equiva.workflow import orchestrator as _o

    rng, real_uuid4 = random.Random(20261208), uuid.uuid4
    uuid.uuid4 = lambda: uuid.UUID(int=rng.getrandbits(128), version=4)
    try:
        _o.bootstrap_demo()
    finally:
        uuid.uuid4 = real_uuid4


if not Path(os.environ["EQUIVA_DB"]).exists():
    _seed_demo()

from equiva.api.main import app  # noqa: E402,F401
