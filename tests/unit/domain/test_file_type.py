"""Real file type detected from the bytes, not the name (P2)."""

from pathlib import Path

import pytest

from onboarding.domain.rules.intake.file_type import FileType, detect_type

ROOT = Path(__file__).resolve().parents[3]


SAMPLES = ROOT / "sample_data"


@pytest.mark.parametrize(
    ("case_id", "filename", "expected"),
    [
        ("01-clean-it-services", "Lumen_registration_form.xlsx", FileType.XLSX),
        ("01-clean-it-services", "Lumen_insurance_certificate.pdf", FileType.PDF),
        ("02-messy-cleaning-contractor", "IMG_20261122_insurance.png", FileType.PNG),
        ("02-messy-cleaning-contractor", "scan_registration.pdf", FileType.PDF),
        ("03-existing-supplier-new-iban", "bank_letter.jpg", FileType.JPG),
        ("05-bad-files", "company_profile.docx", FileType.DOCX),
        ("05-bad-files", "scan_0042.pdf", FileType.PDF),  # corrupt, but the bytes say PDF
        ("06-merged-pdf", "bank_details_export.csv", FileType.CSV),
    ],
)
def test_detects_each_sample_format(case_id, filename, expected):
    data = (SAMPLES / "cases" / case_id / filename).read_bytes()
    assert detect_type(data, filename) is expected


def test_bytes_win_over_the_name():
    png = (SAMPLES / "cases/02-messy-cleaning-contractor/IMG_20261122_insurance.png").read_bytes()
    assert detect_type(png, "invoice.pdf") is FileType.PNG


def test_csv_needs_text_and_a_csv_name():
    assert detect_type(b"a,b\n1,2\n", "data.csv") is FileType.CSV
    assert detect_type(b"a,b\n1,2\n", "data.txt") is FileType.UNKNOWN
    assert detect_type(b"\x00\x01\x02\x03", "data.csv") is FileType.UNKNOWN
    assert detect_type(b"", "empty.csv") is FileType.UNKNOWN
