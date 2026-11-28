"""PNG / JPG → one image page, resized for vision (D-P4c)."""

from io import BytesIO

from PIL import Image

from onboarding.domain.exceptions import ReadError
from onboarding.domain.rules.extraction.pages import PageContent
from onboarding.infrastructure.readers.common import to_png


def read_image(data: bytes) -> list[PageContent]:
    try:
        with Image.open(BytesIO(data)) as image:
            image.load()
            return [PageContent(1, image_png=to_png(image))]
    except Exception as e:
        raise ReadError(f"image could not be opened: {e}") from e
