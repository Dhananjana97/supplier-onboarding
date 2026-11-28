"""Attachment readers: bytes → pages (T32, T33). Each raises ReadError when a file can't be read."""

from onboarding.domain.file_type import FileType
from onboarding.domain.pages import PageContent
from onboarding.infrastructure.readers.common import ReadError
from onboarding.infrastructure.readers.csv import read_csv
from onboarding.infrastructure.readers.image import read_image
from onboarding.infrastructure.readers.pdf import read_pdf
from onboarding.infrastructure.readers.xlsx import read_xlsx

READERS = {
    FileType.PDF: read_pdf,
    FileType.XLSX: read_xlsx,
    FileType.CSV: read_csv,
    FileType.PNG: read_image,
    FileType.JPG: read_image,
}


def read_file(file_type: FileType, data: bytes) -> list[PageContent]:
    return READERS[file_type](data)


__all__ = ["READERS", "PageContent", "ReadError", "read_file"]
