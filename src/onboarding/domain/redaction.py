"""IBAN redaction for everything sent to the LLM (T71, T72).

Every IBAN-shaped string is replaced by [IBAN_1], [IBAN_2]… whether or not its checksum is
valid (the checksum stays a Phase 5 check). Groups may be separated by spaces, a line break or a
Markdown table separator, so a wrapped IBAN is still caught. A second, looser check (checksum-
valid IBANs with any separators) runs on the redacted text; if it finds one the call is blocked.
"""

import re
from typing import Any

_SEP = r"(?:[ \t]*\r?\n[ \t]*|[ \t]*\|[ \t]*|[ \t]+)"
_SPACED = rf"[A-Z]{{2}}\d{{2}}(?:{_SEP}[A-Z0-9]{{4}}){{2,7}}(?:{_SEP}[A-Z0-9]{{1,4}})?"
_UNSPACED = r"[A-Z]{2}\d{2}[A-Z0-9]{11,30}"
IBAN_RE = re.compile(rf"(?<![A-Z0-9])(?:{_SPACED}|{_UNSPACED})(?![A-Z0-9])", re.IGNORECASE)
PLACEHOLDER_RE = re.compile(r"\[IBAN_(\d+)\]")

# IBAN lengths of common countries, for the fail-closed check
IBAN_LENGTHS = {
    "AT": 20, "BE": 16, "CH": 21, "CZ": 24, "DE": 22, "DK": 18, "ES": 24, "FI": 18, "FR": 27,
    "GB": 22, "GR": 27, "HU": 28, "IE": 22, "IT": 27, "LU": 20, "NL": 18, "NO": 15, "PL": 28,
    "PT": 25, "RO": 24, "SE": 24, "SI": 19, "SK": 24,
}  # fmt: skip
_LOOSE_START = re.compile(r"(?<![A-Z0-9])([A-Z]{2})(\d{2})", re.IGNORECASE)
_LOOSE_SEP = set(" \t\r\n|.-/:")


def compact(iban: str) -> str:
    return re.sub(r"[\s|]", "", iban).upper()


def checksum_ok(iban: str) -> bool:
    s = compact(iban)
    if len(s) < 15 or not s[:2].isalpha() or not s[2:4].isdigit() or not s.isalnum():
        return False
    return int("".join(str(int(c, 36)) for c in s[4:] + s[:4])) % 97 == 1


def redact(text: str, mapping: dict[str, str]) -> str:
    """Replaces IBAN-shaped strings; `mapping` (placeholder → original) is extended in place.
    The same IBAN gets the same placeholder within one mapping."""

    def replace(match: re.Match) -> str:
        original = match.group(0)
        if not 15 <= len(compact(original)) <= 34:
            return original
        for placeholder, known in mapping.items():
            if compact(known) == compact(original):
                return placeholder
        placeholder = f"[IBAN_{len(mapping) + 1}]"
        mapping[placeholder] = original
        return placeholder

    return IBAN_RE.sub(replace, text)


def contains_iban(text: str) -> bool:
    """Fail-closed check: any checksum-valid IBAN of a known country, with any separators."""
    for match in _LOOSE_START.finditer(text):
        country = match.group(1).upper()
        length = IBAN_LENGTHS.get(country)
        if length is None:
            continue
        chars = [*match.group(1).upper(), *match.group(2)]
        for c in text[match.end() : match.end() + length * 3]:
            if c.isalnum():
                chars.append(c.upper())
                if len(chars) == length:
                    break
            elif c not in _LOOSE_SEP:
                break
        if len(chars) == length and checksum_ok("".join(chars)):
            return True
    return False


def restore(value: Any, mapping: dict[str, str]) -> Any:
    """Puts the original IBANs back into strings anywhere inside dicts / lists."""
    if not mapping:
        return value
    if isinstance(value, str):
        return PLACEHOLDER_RE.sub(lambda m: mapping.get(m.group(0), m.group(0)), value)
    if isinstance(value, dict):
        return {k: restore(v, mapping) for k, v in value.items()}
    if isinstance(value, list):
        return [restore(v, mapping) for v in value]
    return value
