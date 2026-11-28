"""IBAN checksum (ISO 13616, mod-97; P4). Used by the iban_checksum check (R23, §4.3)."""

import re


def compact_iban(iban: str) -> str:
    return re.sub(r"[\s|]", "", iban).upper()


def iban_checksum_valid(iban: str) -> bool:
    s = compact_iban(iban)
    if not re.fullmatch(r"[A-Z]{2}\d{2}[A-Z0-9]{11,30}", s):
        return False
    return int("".join(str(int(c, 36)) for c in s[4:] + s[:4])) % 97 == 1
