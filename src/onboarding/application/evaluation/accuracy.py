"""Extraction accuracy against sample_data/answers.yaml (R47, D-P9a/b/d). Pure functions.

A field is *correct* when its normalised value equals the answer's value under the type's rule;
expected null + got null is correct; expected value + got null is *missed*; expected null + got a
value is *invented* — the "did it guess?" number.
"""

import re
from collections import defaultdict
from dataclasses import asdict, dataclass, field
from typing import Any

from onboarding.domain.rules.extraction.document_schema import FieldType

CORRECT, WRONG, MISSED, INVENTED = "correct", "wrong", "missed", "invented"
BANDS = [(0.9, "≥ 0.90"), (0.7, "0.70–0.89"), (0.0, "< 0.70")]


def _norm(field_type: FieldType, value: Any) -> Any:
    if value is None:
        return None
    if field_type is FieldType.MONEY and isinstance(value, dict):
        return (float(value.get("amount", 0)), str(value.get("currency", "")).upper())
    text = str(value)
    if field_type in (FieldType.IBAN, FieldType.BIC):
        return re.sub(r"\s", "", text).upper()
    if field_type is FieldType.COUNTRY:
        return text.strip().upper()
    if field_type is FieldType.DATE:
        return text.strip()
    return " ".join(text.split()).casefold()  # text, phone, email, choice


def compare(
    field_type: FieldType, expected: dict | None, got_value: Any, got_normalised: Any
) -> str:
    want = expected.get("value") if expected else None
    got = got_normalised if got_normalised is not None else got_value
    if want is None:
        return CORRECT if got is None else INVENTED
    if got is None:
        return MISSED
    return CORRECT if _norm(field_type, want) == _norm(field_type, got) else WRONG


@dataclass(frozen=True)
class FieldResult:
    case: str
    file: str
    format: str  # text_pdf, scanned_pdf, photo, xlsx, csv
    doc_type: str
    field: str
    outcome: str
    confidence: float | None
    critical: bool
    expected: Any = None
    got: Any = None


@dataclass
class CaseResult:
    case: str
    expected_email_status: str
    email_status: str | None
    expected_queue: str | None
    queue: str | None
    confidence: int | None
    critical_wrong: list[str] = field(default_factory=list)
    slowest_step: str | None = None
    slowest_seconds: float | None = None
    llm_calls: int = 0


def _rate(items: list[FieldResult]) -> dict[str, Any]:
    n = len(items)
    counts = {
        k: sum(1 for i in items if i.outcome == k) for k in (CORRECT, WRONG, MISSED, INVENTED)
    }
    return {"fields": n, **counts, "accuracy": round(counts[CORRECT] / n, 4) if n else None}


def _group(items: list[FieldResult], key) -> dict[str, dict[str, Any]]:
    groups: dict[str, list[FieldResult]] = defaultdict(list)
    for i in items:
        groups[key(i)].append(i)
    return {k: _rate(v) for k, v in sorted(groups.items())}


def band(confidence: float | None) -> str:
    c = confidence or 0.0
    return next(label for floor, label in BANDS if c >= floor)


def threshold_check(cases: list[CaseResult], threshold: int) -> dict[str, Any]:
    """D-P9d: a case with a wrong critical field that still scored ≥ threshold is a miss of the
    threshold; propose the lowest threshold that would have excluded it — the user decides."""
    misses = [c for c in cases if c.critical_wrong and (c.confidence or 0) >= threshold]
    proposal = max(c.confidence for c in misses) + 1 if misses else None
    return {
        "threshold": threshold,
        "holds": not misses,
        "misses": [c.case for c in misses],
        "proposed_threshold": proposal,
    }


def summarise(fields: list[FieldResult], cases: list[CaseResult], threshold: int) -> dict[str, Any]:
    with_value = [f for f in fields if f.got is not None]
    return {
        "overall": _rate(fields),
        "per_field": _group(fields, lambda f: f"{f.doc_type}.{f.field}"),
        "per_document_type": _group(fields, lambda f: f.doc_type),
        "per_format": _group(fields, lambda f: f.format),
        "by_confidence": _group(with_value, lambda f: band(f.confidence)),
        "invented": [asdict(f) for f in fields if f.outcome == INVENTED],
        "errors": [asdict(f) for f in fields if f.outcome in (WRONG, MISSED, INVENTED)],
        "cases": [asdict(c) for c in cases],
        "threshold": threshold_check(cases, threshold),
    }


def _pct(rate: dict[str, Any]) -> str:
    return "—" if rate["accuracy"] is None else f"{rate['accuracy'] * 100:.1f}%"


def to_markdown(summary: dict[str, Any], meta: dict[str, Any]) -> str:
    o = summary["overall"]
    lines = [
        "# Extraction accuracy report",
        "",
        f"Generated {meta['date']} by `python -m onboarding.presentation.cli.eval accuracy` ({meta['mode']}). Models: "
        + ", ".join(f"{role} `{model}`" for role, model in meta["models"].items())
        + f"; embeddings `{meta['embedding_model']}`. Answer key: `sample_data/answers.yaml`.",
        "",
        (
            "Correct = the normalised value equals the answer (text ignoring case and spacing; dates ISO; "
            "money amount and currency; country ISO-2; IBAN / BIC without spaces). **Missed** = the answer "
            "has a value but nothing was extracted. **Invented** = a value was extracted where the document "
            "has none."
        ),
        "",
        (
            f"> The test set is small — 5 onboarding cases, {o['fields']} fields. Enough to show the "
            "method and catch regressions, not to calibrate a threshold with confidence."
        ),
        "",
        "## Overall",
        "",
        "| Fields | Correct | Wrong | Missed | Invented | Accuracy |",
        "|---|---|---|---|---|---|",
        f"| {o['fields']} | {o['correct']} | {o['wrong']} | {o['missed']} | {o['invented']} | **{_pct(o)}** |",
        "",
    ]

    def table(title: str, rows: dict[str, dict[str, Any]], first: str) -> None:
        lines.extend([f"## {title}", "", f"| {first} | Fields | Correct | Wrong | Missed | Invented | Accuracy |",
                      "|---|---|---|---|---|---|---|"])  # fmt: skip
        for k, r in rows.items():
            lines.append(
                f"| {k} | {r['fields']} | {r['correct']} | {r['wrong']} | {r['missed']} | {r['invented']} | {_pct(r)} |"
            )
        lines.append("")

    table("By source format", summary["per_format"], "Format")
    table("By document type", summary["per_document_type"], "Document type")
    table("By confidence (fields with a value)", summary["by_confidence"], "Field confidence")
    table("By field", summary["per_field"], "Field")

    lines.extend(["## Every error", ""])
    if summary["errors"]:
        lines.extend(
            [
                "| Case | File | Field | Outcome | Expected | Got | Confidence |",
                "|---|---|---|---|---|---|---|",
            ]
        )
        for e in summary["errors"]:
            lines.append(
                f"| {e['case']} | {e['file']} | {e['field']} | {e['outcome']} | {e['expected']} | {e['got']} | {e['confidence']} |"
            )
    else:
        lines.append("None.")
    lines.append("")

    t = summary["threshold"]
    lines.extend(
        [
            "## Cases: routing, confidence threshold, cost",
            "",
            "| Case | Email status | Queue (expected) | Confidence | Critical field wrong | LLM calls | Slowest step |",
            "|---|---|---|---|---|---|---|",
        ]
    )
    for c in summary["cases"]:
        q_ok = "✅" if c["queue"] == c["expected_queue"] else "❌"
        e_ok = "✅" if c["email_status"] == c["expected_email_status"] else "❌"
        slow = f"{c['slowest_step']} ({c['slowest_seconds']:.1f} s)" if c["slowest_step"] else "—"
        lines.append(
            f"| {c['case']} | {e_ok} {c['email_status']} | {q_ok} {c['queue'] or '—'} ({c['expected_queue'] or '—'}) | "
            f"{c['confidence'] if c['confidence'] is not None else '—'} | {', '.join(c['critical_wrong']) or 'no'} | "
            f"{c['llm_calls']} | {slow} |"
        )
    lines.extend([
        "",
        f"**High-confidence threshold ({t['threshold']}):** "
        + ("holds — no case with a wrong critical field scored at or above it."
           if t["holds"] else
           f"missed by {', '.join(t['misses'])}; the lowest threshold that would have excluded them is "
           f"{t['proposed_threshold']}. Changing it is a user decision (B26a)."),
        "",
    ])  # fmt: skip
    return "\n".join(lines)
