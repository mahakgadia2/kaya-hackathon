"""Security regressions: file access confinement, MCP error envelope, upload validation, response headers."""
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from equiva import config, db, llm
from equiva.agents import docs
from equiva.mcp_server import _safe
from equiva.schemas import ToolStatus
from equiva.services import product_svc

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("path", [
    ".env",                                   # secrets file: not a document type
    "equiva/config.py",                       # source code
    "data/../.env",                           # traversal out of data/
    "data/demo/../../equiva/schemas.py",
    str(ROOT.parent / "outside.pdf"),         # a PDF outside the allowed folders
])
def test_documents_outside_allowed_folders_are_refused(path):
    with pytest.raises(docs.DocumentAccessDenied):
        docs.resolve(path)


def test_demo_documents_still_resolve():
    assert docs.resolve("data/demo/spec_alpha.pdf").is_file()


def test_extra_document_folder_can_be_allowed(tmp_path, monkeypatch):
    pdf = tmp_path / "judge_spec.pdf"
    pdf.write_bytes(b"%PDF-1.4\n")
    with pytest.raises(docs.DocumentAccessDenied):
        docs.resolve(pdf)
    monkeypatch.setenv("EQUIVA_DOC_ROOTS", str(tmp_path))
    assert docs.resolve(pdf) == pdf.resolve()


def test_mcp_tools_return_an_error_envelope_instead_of_reading_arbitrary_files(monkeypatch, tmp_path):
    monkeypatch.setattr(llm, "CACHE_DIR", tmp_path / "llm_cache")
    for call in (lambda: _safe(product_svc.read_nameplate)(str(ROOT / "README.md")),
                 lambda: _safe(product_svc.extract_requirements)("C:/Windows/win.ini"),
                 lambda: _safe(product_svc.discover_candidates)([], catalogue_path=".env")):
        r = call()
        assert r.status == ToolStatus.ERROR and r.requires_human_review
        assert "allowed" in r.errors[0]   # refused by docs.resolve, file never opened


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setattr(llm, "CACHE_DIR", tmp_path / "llm_cache")
    db.set_engine(db.get_engine("sqlite://"))
    from equiva.api.main import app
    return TestClient(app)


def test_upload_content_must_match_its_extension(client):
    cid = client.post("/api/demo/reset").json()["case_id"]
    fake = client.post(f"/api/cases/{cid}/documents", files={"file": ("spec.pdf", b"<script>alert(1)</script>", "application/pdf")})
    assert fake.status_code == 415
    real = client.post(f"/api/cases/{cid}/documents", files={"file": ("spec.pdf", (ROOT / "data/demo/spec_alpha.pdf").read_bytes(), "application/pdf")})
    assert real.status_code == 200


def test_security_headers_and_page_bounds(client):
    b = client.post("/api/demo/reset").json()
    r = client.get("/")
    assert r.headers["X-Content-Type-Options"] == "nosniff"
    assert r.headers["X-Frame-Options"] == "DENY"
    assert "connect-src 'self'" in r.headers["Content-Security-Policy"]
    doc = b["spec_document_id"]
    assert client.get(f"/api/documents/{doc}/pages/1.png").status_code == 200
    assert client.get(f"/api/documents/{doc}/pages/0.png").status_code == 404
    assert client.get(f"/api/documents/{doc}/pages/999.png").status_code == 404
