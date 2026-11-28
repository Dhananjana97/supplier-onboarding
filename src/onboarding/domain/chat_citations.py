"""Chat citations (D-P7i, same rule as D-P6e): the model marks each claim with
[[policy:§4.3]], [[supplier:<id>]] or [[document:<file name>]]; code keeps the markers that point
to something real and removes the rest, flagging the answer as holding an unverified claim."""

import re
from dataclasses import dataclass, field

MARKER_RE = re.compile(r"\[\[(policy|supplier|document):([^\]]+)\]\]")


@dataclass(frozen=True)
class CheckedAnswer:
    content: str  # valid markers kept, invalid ones removed
    citations: list[dict[str, str]] = field(default_factory=list)  # kind, ref, label
    unverified: bool = False


def check_citations(
    text: str, policy: dict[str, str], suppliers: dict[str, str], documents: set[str]
) -> CheckedAnswer:
    """policy: ref → title · suppliers: id → name · documents: file names in the case."""
    citations: list[dict[str, str]] = []
    unverified = False

    def keep(match: re.Match) -> str:
        nonlocal unverified
        kind, ref = match.group(1), match.group(2).strip()
        label = {
            "policy": f"{ref} {policy[ref]}" if ref in policy else None,
            "supplier": suppliers.get(ref),
            "document": ref if ref in documents else None,
        }[kind]
        if label is None:
            unverified = True
            return ""
        entry = {"kind": kind, "ref": ref, "label": label}
        if entry not in citations:
            citations.append(entry)
        return f"[[{kind}:{ref}]]"

    content = MARKER_RE.sub(keep, text)
    content = re.sub(r"(?<=\S)[ \t]{2,}", " ", content)  # gaps left by removed markers
    content = re.sub(r"[ \t]+([.,;:])", r"\1", content).strip()
    return CheckedAnswer(content, citations, unverified)
