"""Placeholder-safe streaming (D-P7g): text streams out as it arrives, but from a "[" it is held
back until the bracket closes, so "[IBAN_1]" split across chunks is restored to the real value,
and a citation marker like "[[policy:§4.3]]" reaches the browser whole."""

from onboarding.domain.redaction import PLACEHOLDER_RE

MAX_HOLD = 80  # a "[" that never closes is let through after this many characters


class StreamRestorer:
    def __init__(self, mapping: dict[str, str]):
        self.mapping = mapping
        self._buffer = ""

    def _restore(self, text: str) -> str:
        return PLACEHOLDER_RE.sub(lambda m: self.mapping.get(m.group(0), m.group(0)), text)

    def feed(self, chunk: str) -> str:
        self._buffer += chunk
        out = []
        while self._buffer:
            start = self._buffer.find("[")
            if start == -1:
                out.append(self._buffer)
                self._buffer = ""
                break
            out.append(self._buffer[:start])
            rest = self._buffer[start:]
            depth_close = "]]" if rest.startswith("[[") else "]"
            end = rest.find(depth_close)
            if end == -1:
                if len(rest) > MAX_HOLD:  # not a placeholder or marker after all
                    out.append(rest[0])
                    self._buffer = rest[1:]
                    continue
                self._buffer = rest
                break
            out.append(rest[: end + len(depth_close)])
            self._buffer = rest[end + len(depth_close) :]
        return self._restore("".join(out))

    def flush(self) -> str:
        text, self._buffer = self._buffer, ""
        return self._restore(text)
