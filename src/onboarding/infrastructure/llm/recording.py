"""Recorded LLM and embedding responses for tests and the eval (T20, D-P9e/f/g).

Recording sits BELOW RedactingLLM, so what is written to disk holds IBAN placeholders only; a
recording that still contains an IBAN-shaped string is refused — except the answer to a call that
sent an image: images reach the model unredacted (known gap R49b), so it can read a real IBAN off
a scan or photo (decided 28 Nov; those recordings are marked `image_call`). Each call is one JSON file named
by a sha256 key of what was asked (role, model, system, messages with images by byte hash,
schema / tool names). A replay miss fails with a hint to re-record (D-P9g).
"""

import hashlib
import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from onboarding.domain.interfaces.llm import LLM, ToolTurn
from onboarding.domain.redaction import contains_iban

RECORD_HINT = (
    "record with: uv run pytest -m integration --record-missing (new calls only) or --record"
    " (everything); needs API keys"
)


class ReplayMiss(LookupError):
    pass


ROLES = ("gate", "classify", "extract", "agent", "chat")
MODELS_FILE = "models.json"


def _models_of(settings: Any) -> dict[str, Any]:
    return {
        "llm": {role: settings.model_for(role) for role in ROLES},
        "embedding_model": settings.embedding_model,
        "embedding_dimensions": settings.embedding_dimensions,
    }


class PinMismatch(ValueError):
    """--record-missing would file a response from one model under another model's key."""


def pinned_models(
    root: Path, settings: Any, *, record: bool, missing_only: bool = False
) -> dict[str, Any]:
    """The models a recording was made with. Recording writes them to `root/models.json`; replay
    reads them back and uses them whatever `.env` says, so replay keys match on any checkout
    (decided 28 Nov). Changing a model therefore means re-recording.

    `missing_only` (record only the calls with no recording yet, 29 Nov) keeps the pins as they
    are. The embedding model must match `.env` here; RecordingLLM refuses a new call whose `.env`
    model is not the pinned one, because its answer would be filed under the pinned model's key."""
    path = Path(root) / MODELS_FILE
    if record and missing_only:
        if not path.exists():
            raise ReplayMiss(f"{path} not found — record everything with --record first")
        pins = json.loads(path.read_text())
        live = (settings.embedding_model, settings.embedding_dimensions)
        if live != (pins["embedding_model"], pins["embedding_dimensions"]):
            raise PinMismatch(
                f"--record-missing: embeddings would run on {live} (.env) but are pinned to "
                f"{pins['embedding_model']}/{pins['embedding_dimensions']}. Match .env or use --record."
            )
        return pins
    if record:
        pins = _models_of(settings)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(pins, indent=1, sort_keys=True) + "\n")
        return pins
    if not path.exists():
        raise ReplayMiss(f"{path} not found — re-record with --record (needs API keys)")
    return json.loads(path.read_text())


def _canonical(value: Any) -> Any:
    """Messages with image data replaced by its hash, so keys stay short and stable."""
    if isinstance(value, dict):
        if value.get("type") == "image":
            data = (value.get("source") or {}).get("data", "")
            return {"type": "image", "sha256": hashlib.sha256(str(data).encode()).hexdigest()}
        return {k: _canonical(v) for k, v in sorted(value.items())}
    if isinstance(value, list):
        return [_canonical(v) for v in value]
    return value


def has_image(messages: Any) -> bool:
    return '"type": "image"' in json.dumps(messages, default=str)


def call_key(kind: str, payload: dict[str, Any]) -> str:
    raw = json.dumps({"kind": kind, **_canonical(payload)}, sort_keys=True, default=str)
    return hashlib.sha256(raw.encode()).hexdigest()[:32]


class _Store:
    def __init__(self, folder: Path):
        self.folder = Path(folder)

    def path(self, key: str) -> Path:
        return self.folder / f"{key}.json"

    def save(self, key: str, record: dict[str, Any]) -> None:
        text = json.dumps(record, indent=1, sort_keys=True, default=str)
        if contains_iban(text) and not record.get("image_call"):
            raise ValueError(f"refusing to record {key}: an IBAN would be written to disk (T72)")
        self.folder.mkdir(parents=True, exist_ok=True)
        self.path(key).write_text(text + "\n")

    def has(self, key: str) -> bool:
        return self.path(key).exists()

    def load(self, key: str, what: str) -> dict[str, Any]:
        path = self.path(key)
        if not path.exists():
            raise ReplayMiss(f"no recording for {what} ({key}) in {self.folder} — {RECORD_HINT}")
        return json.loads(path.read_text())


class RecordingLLM:
    """Wraps the provider LLM: calls through and writes each response (record) or answers from
    the files (replay, inner=None). With `missing_only`, a call that already has a recording is
    answered from it and only the new calls go to the provider (29 Nov)."""

    def __init__(
        self,
        folder: Path,
        inner: LLM | None = None,
        model_of=lambda role: role,
        *,
        missing_only: bool = False,
        live_model_of=None,
    ):
        """`live_model_of`: the model the provider really uses per role (.env); with
        `missing_only` a new call is refused when it differs from the pinned `model_of`."""
        self._store = _Store(folder)
        self._inner = inner
        self._model_of = model_of
        self._missing_only = missing_only
        self._live_model_of = live_model_of
        self.calls = 0

    def _payload(self, role, messages, system, **extra):
        return {
            "role": role,
            "model": self._model_of(role),
            "system": system,
            "messages": messages,
            **extra,
        }

    def _replay(self, kind: str, payload: dict) -> tuple[str, dict | None]:
        key = call_key(kind, payload)
        if self._inner is None or (self._missing_only and self._store.has(key)):
            return key, self._store.load(key, f"{kind} call for role {payload['role']!r}")
        role = payload["role"]
        if self._missing_only and self._live_model_of is not None:
            live, pinned = self._live_model_of(role), payload["model"]
            if live != pinned:
                raise PinMismatch(
                    f"--record-missing: a new {role!r} call would run on {live} (.env) but is "
                    f"filed under the pinned {pinned}. Set {pinned} for {role!r} in .env, or "
                    "re-record everything with --record."
                )
        return key, None

    def text(self, role, messages, *, system="", max_tokens=4096) -> str:
        self.calls += 1
        key, rec = self._replay("text", self._payload(role, messages, system))
        if rec is not None:
            return rec["response"]
        out = self._inner.text(role, messages, system=system, max_tokens=max_tokens)
        self._store.save(
            key, {"kind": "text", "role": role, "response": out, "image_call": has_image(messages)}
        )
        return out

    def structured[T: BaseModel](
        self, role, messages, schema: type[T], *, system="", max_tokens=16000
    ) -> T:
        self.calls += 1
        fields = sorted(schema.model_fields)
        key, rec = self._replay(
            "structured",
            self._payload(role, messages, system, schema=schema.__name__, fields=fields),
        )
        if rec is not None:
            return schema.model_validate(rec["response"])
        out = self._inner.structured(role, messages, schema, system=system, max_tokens=max_tokens)
        self._store.save(
            key,
            {
                "kind": "structured",
                "role": role,
                "schema": schema.__name__,
                "response": out.model_dump(mode="json"),
                "image_call": has_image(messages),
            },
        )
        return out

    def tools(self, role, messages, tools, *, system="", max_tokens=4096) -> ToolTurn:
        self.calls += 1
        names = sorted(t["name"] for t in tools)
        key, rec = self._replay("tools", self._payload(role, messages, system, tools=names))
        if rec is not None:
            return ToolTurn(rec["stop_reason"], rec["content"])
        turn = self._inner.tools(role, messages, tools, system=system, max_tokens=max_tokens)
        self._store.save(
            key,
            {
                "kind": "tools",
                "role": role,
                "stop_reason": turn.stop_reason,
                "content": turn.content,
                "image_call": has_image(messages),
            },
        )
        return turn

    def stream(self, role, messages, *, system="", max_tokens=4096, tools=None) -> Iterator[str]:
        self.calls += 1
        key, rec = self._replay("stream", self._payload(role, messages, system))
        if rec is not None:
            yield from rec["chunks"]
            return
        chunks = list(
            self._inner.stream(role, messages, system=system, max_tokens=max_tokens, tools=tools)
        )
        self._store.save(
            key,
            {"kind": "stream", "role": role, "chunks": chunks, "image_call": has_image(messages)},
        )
        yield from chunks


class RecordingEmbedder:
    """Same idea for embeddings (D-P9f): vectors rounded to 6 decimals."""

    def __init__(
        self,
        folder: Path,
        inner=None,
        model: str = "",
        dimensions: int = 1536,
        *,
        missing_only: bool = False,
    ):
        self._store = _Store(folder)
        self._inner = inner
        self._missing_only = missing_only
        self._model = model
        self.dimensions = inner.dimensions if inner else dimensions

    def _call(self, kind: str, texts: list[str]) -> list[list[float]]:
        key = call_key(
            f"embed-{kind}", {"model": self._model, "dimensions": self.dimensions, "texts": texts}
        )
        if self._inner is None or (self._missing_only and self._store.has(key)):
            return self._store.load(key, f"{kind} embedding of {len(texts)} text(s)")["vectors"]
        vectors = (
            self._inner.embed_documents(texts)
            if kind == "documents"
            else [self._inner.embed_query(texts[0])]
        )
        vectors = [[round(x, 6) for x in v] for v in vectors]
        self._store.save(key, {"kind": f"embed-{kind}", "count": len(texts), "vectors": vectors})
        return vectors

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return self._call("documents", texts) if texts else []

    def embed_query(self, text: str) -> list[float]:
        return self._call("query", [text])[0]
