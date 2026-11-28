"""The real type of an attachment, detected from its bytes, not its name (D-P3h)."""

from enum import StrEnum

import filetype


class FileType(StrEnum):
    PDF = "pdf"
    PNG = "png"
    JPG = "jpg"
    XLSX = "xlsx"
    CSV = "csv"
    DOCX = "docx"
    UNKNOWN = "unknown"


MIME = {
    FileType.PDF: "application/pdf",
    FileType.PNG: "image/png",
    FileType.JPG: "image/jpeg",
    FileType.XLSX: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    FileType.CSV: "text/csv",
    FileType.DOCX: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    FileType.UNKNOWN: "application/octet-stream",
}

SUPPORTED = {FileType.PDF, FileType.PNG, FileType.JPG, FileType.XLSX, FileType.CSV}


def _is_text(data: bytes) -> bool:
    if b"\x00" in data[:4096]:
        return False
    try:
        data[:65536].decode("utf-8")
    except UnicodeDecodeError:
        try:
            data[:65536].decode("latin-1")
        except UnicodeDecodeError:  # pragma: no cover - latin-1 decodes any byte
            return False
    return True


def detect_type(data: bytes, filename: str) -> FileType:
    kind = filetype.guess(data)
    if kind is not None:
        try:
            return FileType(kind.extension)
        except ValueError:
            return FileType.UNKNOWN
    # CSV has no signature: accept only text that is named .csv
    if filename.lower().endswith(".csv") and data and _is_text(data):
        return FileType.CSV
    return FileType.UNKNOWN
