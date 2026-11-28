"""Normalisation in code (R20, D-P4i): every function returns the normalised value, or None when
the input does not parse for its type."""

import re
from datetime import date
from decimal import Decimal, InvalidOperation

import pycountry
from dateutil import parser as date_parser

from onboarding.domain.rules.extraction.document_schema import FieldSpec, FieldType

_CURRENCY = {"€": "EUR", "eur": "EUR", "euro": "EUR", "euros": "EUR", "$": "USD", "usd": "USD",
             "£": "GBP", "gbp": "GBP", "chf": "CHF"}  # fmt: skip
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_BIC = re.compile(r"^[A-Z]{4}[A-Z]{2}[A-Z0-9]{2}([A-Z0-9]{3})?$")
_IBAN_FORMAT = re.compile(r"^[A-Z]{2}\d{2}[A-Z0-9]{11,30}$")


def normalise_date(text: str) -> str | None:
    text = text.strip()
    if not re.search(r"\d", text):
        return None
    try:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
            return date.fromisoformat(text).isoformat()
        return date_parser.parse(text, dayfirst=True).date().isoformat()  # European, day first
    except (ValueError, OverflowError):
        return None


def _amount(number: str) -> Decimal | None:
    number = number.replace(" ", "").replace(" ", "").replace("'", "")
    if not re.fullmatch(r"\d[\d.,]*", number):
        return None
    if "," in number and "." in number:  # the later separator is the decimal one
        decimal_sep = "," if number.rfind(",") > number.rfind(".") else "."
        thousands = "." if decimal_sep == "," else ","
        number = number.replace(thousands, "").replace(decimal_sep, ".")
    elif "," in number or "." in number:
        sep = "," if "," in number else "."
        parts = number.split(sep)
        if len(parts) > 2 or (len(parts) == 2 and len(parts[1]) == 3):
            number = number.replace(sep, "")  # thousands: 1.000.000 or 1,000,000
        else:
            number = number.replace(sep, ".")  # decimals: 1000,50
    try:
        return Decimal(number)
    except InvalidOperation:
        return None


def normalise_money(text: str) -> dict | None:
    lowered = text.lower()
    currency = next((code for sym, code in _CURRENCY.items() if sym in lowered), None)
    numbers = re.findall(r"\d[\d.,'  ]*\d|\d", text)
    if currency is None or not numbers:
        return None
    amount = _amount(max(numbers, key=len))
    if amount is None:
        return None
    value = int(amount) if amount == amount.to_integral() else float(amount)
    return {"amount": value, "currency": currency}


def normalise_country(text: str) -> str | None:
    text = text.strip()
    if not text:
        return None
    try:
        if len(text) == 2:
            country = pycountry.countries.get(alpha_2=text.upper())
        elif len(text) == 3:
            country = pycountry.countries.get(alpha_3=text.upper())
        else:
            country = pycountry.countries.lookup(text)
    except LookupError:
        return None
    return country.alpha_2 if country else None


def normalise_iban(text: str) -> str | None:
    """Format only — the checksum is a Phase 5 check (D-P4g), never fixed here."""
    compact = re.sub(r"[\s|]", "", text).upper()
    return compact if _IBAN_FORMAT.fullmatch(compact) else None


def normalise_bic(text: str) -> str | None:
    compact = re.sub(r"\s", "", text).upper()
    return compact if _BIC.fullmatch(compact) else None


def normalise_email(text: str) -> str | None:
    text = text.strip()
    return text.lower() if _EMAIL.fullmatch(text) else None


def normalise_choice(text: str, choices: tuple[str, ...]) -> str | None:
    """'On-site contractor (cleaning)' → 'on_site_contractors': every word of the choice must
    start a word of the text (plural 's' ignored)."""
    words = re.sub(r"[^a-z0-9]+", " ", text.lower()).split()
    for choice in choices:
        wanted = [w.rstrip("s") or w for w in choice.split("_")]
        if all(any(word.startswith(w) for word in words) for w in wanted):
            return choice
    return None


def normalise(spec: FieldSpec, value: str | None):
    if value is None or not str(value).strip():
        return None
    value = str(value)
    match spec.type:
        case FieldType.DATE:
            return normalise_date(value)
        case FieldType.MONEY:
            return normalise_money(value)
        case FieldType.COUNTRY:
            return normalise_country(value)
        case FieldType.IBAN:
            return normalise_iban(value)
        case FieldType.BIC:
            return normalise_bic(value)
        case FieldType.EMAIL:
            return normalise_email(value)
        case FieldType.CHOICE:
            return normalise_choice(value, spec.choices)
        case _:  # text, phone
            return " ".join(value.split())
