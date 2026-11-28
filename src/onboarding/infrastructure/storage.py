"""File storage behind a small interface (T49: local Docker volume; P3 paths)."""

import re
from pathlib import Path
from typing import Protocol


class FileStorage(Protocol):
    def save(self, key: str, data: bytes) -> str: ...

    def read(self, key: str) -> bytes: ...


def safe_name(filename: str) -> str:
    name = Path(filename).name or "file"
    return re.sub(r"[^A-Za-z0-9._-]+", "_", name)[:150]


def email_key(email_id: object) -> str:
    return f"emails/{email_id}.eml"


def attachment_key(request_id: object, attachment_id: object, filename: str) -> str:
    return f"{request_id}/{attachment_id}-{safe_name(filename)}"


class LocalStorage:
    def __init__(self, root: Path | str):
        self.root = Path(root)

    def _path(self, key: str) -> Path:
        path = (self.root / key).resolve()
        if self.root.resolve() not in path.parents:
            raise ValueError(f"key escapes the storage root: {key}")
        return path

    def save(self, key: str, data: bytes) -> str:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return key

    def read(self, key: str) -> bytes:
        return self._path(key).read_bytes()
