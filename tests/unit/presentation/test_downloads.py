"""Attachment downloads: the Content-Disposition header, which files open in the browser, and the
download route with in-memory fakes (no database)."""

import uuid

import pytest
from fastapi.testclient import TestClient

from onboarding.presentation.web import dependencies
from onboarding.presentation.web import main as app_module
from onboarding.presentation.web.downloads import content_disposition, opens_inline
from tests.fakes import MemoryStorage

# ── Content-Disposition ─────────────────────────────────────────────────────────


def test_plain_name_gets_both_forms():
    assert content_disposition("invoice.pdf", inline=False) == (
        "attachment; filename=\"invoice.pdf\"; filename*=UTF-8''invoice.pdf"
    )


def test_inline_disposition():
    assert content_disposition("scan.png", inline=True).startswith('inline; filename="scan.png"')


@pytest.mark.parametrize(
    "name",
    ['evil".pdf', "line\r\nSet-Cookie: x=1.pdf", "../../etc/passwd", "a;b,c\\d.pdf", "tab\there"],
)
def test_untrusted_names_cannot_break_the_header(name):
    header = content_disposition(name, inline=False)
    assert "\r" not in header and "\n" not in header and "\t" not in header
    fallback = header.split('filename="')[1].split('"')[0]
    assert '"' not in fallback and "\\" not in fallback and "/" not in fallback
    encoded = header.split("filename*=UTF-8''")[1]
    assert all(c.isalnum() or c in "%-._~_" for c in encoded)


def test_unicode_name_keeps_the_real_name_in_the_encoded_form():
    header = content_disposition("Überweisung é.pdf", inline=False)
    assert 'filename="_berweisung_.pdf"' in header
    assert "filename*=UTF-8''%C3%9Cberweisung%20%C3%A9.pdf" in header


def test_empty_name_falls_back_to_file():
    assert 'filename="file"' in content_disposition("", inline=False)


# ── what opens in the browser ───────────────────────────────────────────────────


@pytest.mark.parametrize("content_type", ["application/pdf", "image/png", "image/jpeg"])
def test_pdf_and_images_open_inline(content_type):
    assert opens_inline(content_type, "extracted")


@pytest.mark.parametrize(
    "content_type",
    [
        "text/csv",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "application/octet-stream",
        "text/html",
        "image/svg+xml",
    ],
)
def test_everything_else_downloads(content_type):
    assert not opens_inline(content_type, "extracted")


@pytest.mark.parametrize("status", ["failed", "unsupported"])
def test_failed_files_always_download(status):
    assert not opens_inline("application/pdf", status)


# ── the route ───────────────────────────────────────────────────────────────────

EMAIL = uuid.uuid4()
OTHER_EMAIL = uuid.uuid4()
PDF = uuid.uuid4()
CSV = uuid.uuid4()
GONE = uuid.uuid4()
FAILED = uuid.uuid4()


ROWS = {
    (EMAIL, PDF): ("Contract é.pdf", "application/pdf", "r/pdf", "extracted"),
    (EMAIL, CSV): ("bank.csv", "text/csv", "r/csv", "extracted"),
    (EMAIL, GONE): ("gone.pdf", "application/pdf", "r/gone", "stored"),
    (EMAIL, FAILED): ("broken.pdf", "application/pdf", "r/failed", "failed"),
}


class StubEmailQueries:
    def attachment(self, email_id, attachment_id):
        row = ROWS.get((email_id, attachment_id))
        if row is None:
            return None
        filename, content_type, path, status = row
        return {"filename": filename, "content_type": content_type,
                "storage_path": path, "status": status}  # fmt: skip


@pytest.fixture
def client(monkeypatch):
    storage = MemoryStorage()
    storage.save("r/pdf", b"%PDF-1.7 bytes")
    storage.save("r/csv", b"iban\nNL00")
    storage.save("r/failed", b"%PDF broken")
    monkeypatch.setattr(dependencies, "email_queries", lambda: StubEmailQueries())
    monkeypatch.setattr(dependencies, "storage", lambda: storage)
    return TestClient(app_module.app)


def test_pdf_is_served_inline_with_safe_headers(client):
    r = client.get(f"/emails/{EMAIL}/attachments/{PDF}")
    assert r.status_code == 200 and r.content == b"%PDF-1.7 bytes"
    assert r.headers["content-type"] == "application/pdf"
    assert r.headers["content-disposition"].startswith('inline; filename="Contract_.pdf"')
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["cache-control"] == "private, no-store"


def test_csv_downloads(client):
    r = client.get(f"/emails/{EMAIL}/attachments/{CSV}")
    assert r.status_code == 200
    assert r.headers["content-disposition"].startswith("attachment;")


def test_failed_pdf_downloads(client):
    r = client.get(f"/emails/{EMAIL}/attachments/{FAILED}")
    assert r.headers["content-disposition"].startswith("attachment;")


def test_attachment_of_another_email_is_404(client):
    assert client.get(f"/emails/{OTHER_EMAIL}/attachments/{PDF}").status_code == 404


def test_unknown_attachment_is_404(client):
    assert client.get(f"/emails/{EMAIL}/attachments/{uuid.uuid4()}").status_code == 404


def test_missing_file_is_404(client):
    assert client.get(f"/emails/{EMAIL}/attachments/{GONE}").status_code == 404


def test_non_uuid_ids_are_rejected(client):
    assert client.get(f"/emails/{EMAIL}/attachments/..%2F..%2Fetc%2Fpasswd").status_code in (
        404,
        422,
    )
