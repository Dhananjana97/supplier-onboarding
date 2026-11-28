"""Attachment readers: every format to Markdown pages or images (T32, T33)."""

from pathlib import Path

import pytest

from onboarding.domain.exceptions import ReadError
from onboarding.domain.rules.intake.file_type import FileType
from onboarding.infrastructure.readers import read_file

ROOT = Path(__file__).resolve().parents[3]


CASES = ROOT / "sample_data" / "cases"


@pytest.mark.parametrize(
    ("path", "file_type", "kinds"),
    [
        ("01-clean-it-services/Lumen_insurance_certificate.pdf", FileType.PDF, ["text"]),
        ("01-clean-it-services/Lumen_registration_form.xlsx", FileType.XLSX, ["text"]),
        ("02-messy-cleaning-contractor/scan_registration.pdf", FileType.PDF, ["image"]),
        ("02-messy-cleaning-contractor/IMG_20261122_insurance.png", FileType.PNG, ["image"]),
        ("03-existing-supplier-new-iban/bank_letter.jpg", FileType.JPG, ["image"]),
        ("06-merged-pdf/Scheldt_Steel_onboarding.pdf", FileType.PDF, ["text", "text"]),
        ("06-merged-pdf/bank_details_export.csv", FileType.CSV, ["text"]),
    ],
)
def test_every_format_is_read_to_pages(path, file_type, kinds):
    pages = read_file(file_type, (CASES / path).read_bytes())
    assert [("image" if p.is_image else "text") for p in pages] == kinds
    assert [p.page_number for p in pages] == list(range(1, len(kinds) + 1))


def test_text_pages_are_markdown_with_the_values():
    pdf = read_file(
        FileType.PDF, (CASES / "01-clean-it-services/Lumen_bank_confirmation.pdf").read_bytes()
    )
    assert "NL61 NHVB 0417 2905 31" in pdf[0].markdown and "|" in pdf[0].markdown
    xlsx = read_file(
        FileType.XLSX, (CASES / "01-clean-it-services/Lumen_registration_form.xlsx").read_bytes()
    )
    assert "74120385" in xlsx[0].markdown and xlsx[0].markdown.startswith("## Sheet:")


def test_images_are_resized_for_vision():
    from io import BytesIO

    from PIL import Image

    page = read_file(
        FileType.PNG,
        (CASES / "02-messy-cleaning-contractor/IMG_20261122_insurance.png").read_bytes(),
    )[0]
    with Image.open(BytesIO(page.image_png)) as img:
        assert max(img.size) <= 1568


def test_corrupt_pdf_raises():
    with pytest.raises(ReadError):
        read_file(FileType.PDF, (CASES / "05-bad-files/scan_0042.pdf").read_bytes())
