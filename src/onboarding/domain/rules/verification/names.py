"""Company-name comparison (D-P5h): normalise, then compare equal."""

import re
import unicodedata

LEGAL_FORMS = {
    "bv", "nv", "vof", "cv", "ltd", "limited", "llc", "inc", "plc", "gmbh", "ag", "kg", "sa",
    "sarl", "sas", "srl", "spa", "oy", "ab", "as", "aps", "bvba", "sprl", "holding",
}  # fmt: skip


def normalise_name(name: str) -> str:
    """'Van der Molen Logistiek B.V.' → 'vandermolenlogistiek'."""
    text = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    text = re.sub(r"\b([a-z])\.(?=[a-z]\.)", r"\1", text)  # b.v. → bv.
    words = re.sub(r"[^a-z0-9]+", " ", text.replace(".", "")).split()
    while words and words[-1] in LEGAL_FORMS:
        words.pop()
    return "".join(words)


def names_match(a: str, b: str) -> bool:
    return bool(normalise_name(a)) and normalise_name(a) == normalise_name(b)
