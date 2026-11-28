"""Split the policy Markdown into one chunk per numbered section (D-P5b), keeping the section
number and title for citations."""

import re
from dataclasses import dataclass

_HEADING = re.compile(r"^(#{2,6})\s+(§[\d.]+)\s+(.*)$", re.MULTILINE)


@dataclass(frozen=True)
class PolicySection:
    ref: str  # e.g. "§4.2"
    title: str  # e.g. "Minimum insurance cover"
    text: str  # the section body (without its sub-sections)


def split_policy(markdown: str) -> list[PolicySection]:
    headings = list(_HEADING.finditer(markdown))
    sections: list[PolicySection] = []
    for i, m in enumerate(headings):
        end = headings[i + 1].start() if i + 1 < len(headings) else len(markdown)
        body = markdown[m.end() : end].strip()
        if body:
            sections.append(PolicySection(ref=m.group(2), title=m.group(3).strip(), text=body))
    return sections
