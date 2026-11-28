"""read_attachment: one stored attachment → page rows (Markdown or a stored image, P2).
Unsupported types and unreadable files get a status and an error, and count as done (T45)."""

import base64
import uuid
from functools import cache
from pathlib import Path

from onboarding.application.steps import step
from onboarding.domain.entities import Page
from onboarding.domain.enums import AttachmentStatus
from onboarding.domain.exceptions import ReadError
from onboarding.domain.interfaces.readers import DocumentReader
from onboarding.domain.interfaces.storage import FileStorage
from onboarding.domain.interfaces.unit_of_work import UnitOfWork
from onboarding.domain.rules.intake.file_type import MIME, SUPPORTED, FileType
from onboarding.domain.rules.intake.storage_keys import page_image_key

_TYPE_BY_MIME = {mime: t for t, mime in MIME.items()}
PROMPTS = Path(__file__).with_name("prompts")


@cache
def prompt(name: str) -> str:
    return (PROMPTS / f"{name}.txt").read_text()


def read_attachment(
    uow: UnitOfWork,
    attachment_id: uuid.UUID,
    email_id: uuid.UUID,
    storage: FileStorage,
    read_file: DocumentReader,
) -> list[Page]:
    attachment = uow.requests.get_attachment(attachment_id)
    file_type = _TYPE_BY_MIME.get(attachment.content_type, FileType.UNKNOWN)
    attachment.status = AttachmentStatus.EXTRACTING
    uow.requests.update_attachment(attachment)
    uow.commit()

    with step(uow, email_id=email_id, request_id=attachment.request_id, name="read_file") as detail:
        detail["file"] = attachment.filename
        detail["type"] = file_type.value
        attachment = uow.requests.get_attachment(attachment_id)
        if file_type not in SUPPORTED:
            attachment.status = AttachmentStatus.UNSUPPORTED
            attachment.error = f"{file_type.value} files are not read"
            uow.requests.update_attachment(attachment)
            detail["result"] = "unsupported"
            return []
        try:
            contents = read_file(file_type, storage.read(attachment.storage_path))
        except ReadError as e:
            attachment.status = AttachmentStatus.FAILED
            attachment.error = str(e)
            uow.requests.update_attachment(attachment)
            detail["result"] = f"could not be read: {e}"
            return []

        pages: list[Page] = []
        for content in contents:
            image_path = None
            if content.image_png is not None:
                image_path = storage.save(
                    page_image_key(attachment.request_id, attachment.id, content.page_number),
                    content.image_png,
                )
            page = Page(
                attachment_id=attachment.id,
                page_number=content.page_number,
                markdown=content.markdown,
                image_path=image_path,
            )
            uow.documents.add_page(page)
            pages.append(page)
        detail["pages"] = len(pages)
        detail["image_pages"] = sum(1 for p in pages if p.image_path)
    return pages


def page_blocks(pages: list[Page], storage: FileStorage) -> list[dict]:
    """LLM content blocks for pages: a text block per Markdown page, an image block per image."""
    blocks: list[dict] = []
    for page in pages:
        blocks.append({"type": "text", "text": f"--- Page {page.page_number} ---"})
        if page.image_path:
            data = base64.b64encode(storage.read(page.image_path)).decode()
            blocks.append({
                "type": "image",
                "source": {"type": "base64", "media_type": "image/png", "data": data},
            })  # fmt: skip
        else:
            blocks.append({"type": "text", "text": page.markdown or "(empty page)"})
    return blocks
