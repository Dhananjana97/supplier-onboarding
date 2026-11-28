"""A page read from an attachment: Markdown text, or an image for vision (T32, T33)."""

from dataclasses import dataclass

SCANNED_TEXT_THRESHOLD = 20  # D-P4b: fewer non-space characters → treat the page as scanned
MAX_IMAGE_EDGE = 1568  # D-P4c: long edge in pixels sent to vision
SCAN_DPI = 150  # D-P4c


@dataclass(frozen=True)
class PageContent:
    page_number: int  # 1-based within the attachment
    markdown: str | None = None
    image_png: bytes | None = None  # set for scanned pages and photos

    @property
    def is_image(self) -> bool:
        return self.image_png is not None


def is_scanned(text: str) -> bool:
    return sum(1 for c in text if not c.isspace()) < SCANNED_TEXT_THRESHOLD
