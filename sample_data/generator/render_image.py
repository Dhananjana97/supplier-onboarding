"""Scanned PDFs and phone photos (P6): the document drawn as an image, then made to look scanned
or photographed — slight rotation, grey background, noise, blur, JPEG artefacts; fixed seed."""

import random
import textwrap
from io import BytesIO
from pathlib import Path

import reportlab
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from sample_data.generator.write_text import WrittenDocument

DPI = 150
PAGE = (1240, 1754)  # A4 at 150 dpi
_FONT_DIR = Path(reportlab.__file__).parent / "fonts"  # Bitstream Vera, bundled (has €)


def _font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(_FONT_DIR / ("VeraBd.ttf" if bold else "Vera.ttf")), size)


def draw_document(doc: WrittenDocument) -> Image.Image:
    img = Image.new("L", PAGE, 255)
    d = ImageDraw.Draw(img)
    x, y, right = 110, 120, PAGE[0] - 110
    title, heading, body = _font(46, True), _font(32, True), _font(26)
    d.text((x, y), doc.title, font=title, fill=0)
    y += 90
    for block in doc.blocks:
        if block.kind == "heading":
            y += 18
            d.text((x, y), block.text, font=heading, fill=0)
            y += 52
        elif block.kind == "paragraph":
            for line in textwrap.wrap(block.text, 70):
                d.text((x, y), line, font=body, fill=0)
                y += 36
            y += 14
        else:
            labels = textwrap.wrap(block.label, 24) or [""]
            values = textwrap.wrap(block.value, 38, break_on_hyphens=False) or [""]
            for i, line in enumerate(labels):
                d.text((x, y + i * 34), line, font=body, fill=60)
            for i, line in enumerate(values):
                d.text((x + 420, y + i * 34), line, font=body, fill=0)
            y += 34 * max(len(labels), len(values))
            d.line((x + 410, y, right, y), fill=150, width=1)
            y += 14
    return img


def _rng(seed: str) -> random.Random:
    return random.Random(seed)


def _noise(img: Image.Image, rng: random.Random, amount: int) -> Image.Image:
    px = img.load()
    w, h = img.size
    for _ in range(w * h // 60):
        x, y = rng.randrange(w), rng.randrange(h)
        px[x, y] = max(0, min(255, px[x, y] + rng.randint(-amount, amount)))
    return img


def scan_effect(img: Image.Image, seed: str) -> Image.Image:
    rng = _rng(seed)
    img = img.point(lambda v: 40 + v * 0.8)  # grey paper, dark grey ink
    img = img.rotate(rng.uniform(1, 3) * rng.choice([-1, 1]), expand=True, fillcolor=225)
    img = _noise(img, rng, 40).filter(ImageFilter.GaussianBlur(0.8))
    buffer = BytesIO()
    img.save(buffer, "JPEG", quality=45)  # JPEG artefacts
    return Image.open(BytesIO(buffer.getvalue())).convert("L")


def photo_effect(img: Image.Image, seed: str) -> Image.Image:
    rng = _rng(seed)
    rgb = Image.merge("RGB", [img.point(lambda v, k=k: 25 + v * k) for k in (0.86, 0.84, 0.78)])
    rgb = rgb.rotate(rng.uniform(1, 3) * rng.choice([-1, 1]), expand=True, fillcolor=(70, 66, 60))
    shade = Image.linear_gradient("L").resize(rgb.size).point(lambda v: 255 - v // 5)
    rgb = Image.composite(rgb, Image.new("RGB", rgb.size, (0, 0, 0)), shade)  # uneven light
    return rgb.filter(ImageFilter.GaussianBlur(1.1))


def render_scanned_pdf(doc: WrittenDocument, path: Path, seed: str) -> None:
    scan_effect(draw_document(doc), seed).save(path, "PDF", resolution=DPI)


def render_photo(doc: WrittenDocument, path: Path, seed: str) -> None:
    photo = photo_effect(draw_document(doc), seed)
    if path.suffix.lower() in {".jpg", ".jpeg"}:
        photo.save(path, "JPEG", quality=70)
    else:
        photo.save(path, "PNG", optimize=True)
