"""Phase 4 process_request against real Postgres. The LLM is a fake that answers from
answers.yaml, wrapped in the real RedactingLLM; the fake fails the test if it ever sees an IBAN."""

import re
import shutil
from pathlib import Path

import pytest
import yaml
from sqlalchemy import select

from onboarding.application.use_cases import gate_email as gate
from onboarding.application.use_cases import intake_email as intake
from onboarding.application.use_cases.create_request import claim_request
from onboarding.application.use_cases.process_request import process_request
from onboarding.domain.enums import AttachmentStatus, DocType, DocumentStatus, RequestStatus
from onboarding.domain.redaction import contains_iban
from onboarding.infrastructure.database.models import (
    Attachment,
    Document,
    ExtractedField,
    Finding,
    OnboardingRequest,
    Page,
    PipelineStep,
)
from onboarding.infrastructure.document_types import load_document_schemas
from onboarding.infrastructure.eml_reader import parse_eml
from onboarding.infrastructure.gate_config import load_keywords
from onboarding.infrastructure.llm.redacting import RedactingLLM
from onboarding.infrastructure.storage import LocalStorage
from tests.fakes import FakeEmbedder, onboarding_llm
from tests.integration.conftest import pipeline_kwargs
from tests.integration.test_intake_flow import FakeDispatcher

pytestmark = pytest.mark.integration

ROOT = Path(__file__).resolve().parents[2]
ANSWERS = yaml.safe_load((ROOT / "sample_data/answers.yaml").read_text())["cases"]
SCHEMAS = load_document_schemas(ROOT / "config" / "document_types")
KEYWORDS = load_keywords(ROOT / "config" / "gate.yaml")
TITLE_TO_TYPE = {s.title: t for t, s in SCHEMAS.items()}


class AnswerKeyLLM:
    """Classifies and extracts exactly as answers.yaml says; refuses to see an IBAN."""

    def __init__(self, case_id: str, fail_for: str | None = None):
        self.files = {f["file"]: f for f in ANSWERS[case_id]["files"]}
        self.fail_for = fail_for
        self.calls: list[str] = []

    def _texts(self, messages):
        return [b["text"] for m in messages for b in m["content"] if b.get("type") == "text"]

    def _all_text(self, messages):
        out = []
        for m in messages:
            c = m["content"]
            if isinstance(c, str):
                out.append(c)
            else:
                for b in c:
                    out += [b.get("text", ""), str(b.get("input", "")), str(b.get("content", ""))]
        return out

    def tools(self, role, messages, tools, *, system="", max_tokens=0):
        from onboarding.domain.interfaces.llm import ToolTurn

        assert not any(contains_iban(t) for t in [system, *self._all_text(messages)])
        self.calls.append("agent:tools")
        return ToolTurn("end_turn", [{"type": "text", "text": "Nothing beyond the checks."}])

    def structured(self, role, messages, schema, *, system="", max_tokens=0):
        if role == "agent":
            assert not any(contains_iban(t) for t in [system, *self._all_text(messages)])
            return schema(findings=[], summary="No new issues.")
        texts = self._texts(messages)
        assert not any(contains_iban(t) for t in [system, *texts]), "an IBAN reached the LLM"
        filename = re.match(r"File: (.+?)(?: \(\d+ page|\. Document type)", texts[0]).group(1)
        self.calls.append(f"{role}:{filename}")
        if filename == self.fail_for:
            raise RuntimeError("model unavailable")
        entry = self.files[filename]
        if role == "classify":
            labels = [
                {"page_number": p, "doc_type": d["doc_type"], "confidence": 0.95, "reason": "key"}
                for d in entry["documents"]
                for p in range(d["first_page"], d["last_page"] + 1)
            ]
            return schema(pages=labels)
        title = re.search(r"Document type: (.+?)\.", texts[0]).group(1)
        doc = next(d for d in entry["documents"] if d["doc_type"] == TITLE_TO_TYPE[title].value)
        placeholders = re.findall(r"\[IBAN_\d+\]", "\n".join(texts))
        answers = {}
        for name in schema.model_fields:
            exp = doc["fields"][name]
            value = None if exp is None else exp["shown"]
            if value and name == "iban" and placeholders:  # text pages carry a placeholder
                value = placeholders[0]
            answers[name] = {
                "value": value, "confidence": 0.95 if value else 0.0, "source_quote": value,
                "page_number": doc["first_page"] if value else None,
            }  # fmt: skip
        return schema(**answers)

    def text(self, *a, **k):  # pragma: no cover - not used here
        raise AssertionError


@pytest.fixture
def run(tmp_path, db_session, uow, uow_factory, search):
    storage = LocalStorage(tmp_path / "files")

    def go(case_id: str, llm: AnswerKeyLLM | None = None):
        path = tmp_path / f"{case_id}.eml"
        shutil.copy(ROOT / "sample_data/emails" / f"{case_id}.eml", path)
        dispatcher = FakeDispatcher()
        email_id = intake.intake_file(
            path, uow=uow, storage=storage, dispatcher=dispatcher, parse_email=parse_eml,
            processed_dir=tmp_path / "p", failed_dir=tmp_path / "f",
        ).email_id  # fmt: skip
        gate.process_email(
            email_id, uow=uow, storage=storage, llm=onboarding_llm(),
            dispatcher=dispatcher, keywords=KEYWORDS, parse_email=parse_eml,
        )  # fmt: skip
        request_id = dispatcher.requests[0]
        llm = llm or AnswerKeyLLM(case_id)
        assert process_request(
            request_id, storage=storage, llm=RedactingLLM(llm), schemas=SCHEMAS, max_workers=1,
            **pipeline_kwargs(uow_factory, search, FakeEmbedder()),
        )  # fmt: skip
        db_session.expire_all()
        return request_id, llm

    return go, db_session


def _docs(session, request_id):
    return session.scalars(
        select(Document)
        .where(Document.request_id == request_id)
        .order_by(Document.created_at, Document.first_page)
    ).all()


def _fields(session, document_id):
    return {
        f.name: f
        for f in session.scalars(
            select(ExtractedField).where(ExtractedField.document_id == document_id)
        )
    }


def test_clean_case_fields_match_the_answer_key(run):
    go, session = run
    request_id, _ = go("01-clean-it-services")
    request = session.get(OnboardingRequest, request_id)
    assert request.status is RequestStatus.FAST_TRACK  # Phase 6 routing (was processing, D-P4l)
    assert request.supplier_category.value == "it_services"
    docs = _docs(session, request_id)
    assert [d.doc_type for d in docs] == [
        DocType.REGISTRATION_FORM,
        DocType.INSURANCE_CERTIFICATE,
        DocType.BANK_LETTER,
    ]
    for doc, file_entry in zip(docs, ANSWERS["01-clean-it-services"]["files"], strict=True):
        fields = _fields(session, doc.id)
        for name, exp in file_entry["documents"][0]["fields"].items():
            if exp is None:
                assert fields[name].value is None
            else:
                assert fields[name].normalised_value == exp["value"], name
                assert fields[name].source_quote and fields[name].confidence >= 0.9
    bank = _fields(session, docs[2].id)
    assert bank["iban"].value == "NL61 NHVB 0417 2905 31"  # real value restored from [IBAN_n]
    assert session.scalars(select(Finding).where(Finding.request_id == request_id)).all() == []


def test_merged_pdf_yields_two_documents(run):
    go, session = run
    request_id, _ = go("06-merged-pdf")
    docs = _docs(session, request_id)
    pdf_docs = [
        (d.doc_type, d.first_page, d.last_page)
        for d in docs
        if d.first_page and d.attachment.filename.endswith(".pdf")
    ]
    assert pdf_docs == [(DocType.REGISTRATION_FORM, 1, 1), (DocType.INSURANCE_CERTIFICATE, 2, 2)]
    assert len(docs) == 3


def test_bad_files_are_marked_and_the_request_still_completes(run):
    go, session = run
    request_id, llm = go("05-bad-files")
    atts = {
        a.filename: a
        for a in session.scalars(select(Attachment).where(Attachment.request_id == request_id))
    }
    assert atts["scan_0042.pdf"].status is AttachmentStatus.FAILED and atts["scan_0042.pdf"].error
    assert atts["company_profile.docx"].status is AttachmentStatus.UNSUPPORTED
    assert all(
        atts[n].status is AttachmentStatus.EXTRACTED for n in atts if n.startswith("Hollandia")
    )
    assert not any("scan_0042" in c or "docx" in c for c in llm.calls)  # never sent to the LLM
    messages = [
        f.message for f in session.scalars(select(Finding).where(Finding.request_id == request_id))
    ]
    assert any("scan_0042.pdf could not be read" in m for m in messages)
    assert any("company_profile.docx is not a supported type" in m for m in messages)
    steps = [
        s.step
        for s in session.scalars(
            select(PipelineStep)
            .where(PipelineStep.request_id == request_id)
            .order_by(PipelineStep.started_at)
        )
    ]
    assert steps[steps.index("assemble_request") + 1] == "checks" and steps[-1] == "routing"
    assert steps.count("read_file") == 5


def test_image_pages_are_stored_and_sent_as_images(run):
    go, session = run
    request_id, _ = go("03-existing-supplier-new-iban")
    pages = session.scalars(
        select(Page)
        .join(Attachment)
        .where(Attachment.request_id == request_id, Attachment.filename == "bank_letter.jpg")
    ).all()
    assert len(pages) == 1 and pages[0].image_path and pages[0].markdown is None
    bank = next(d for d in _docs(session, request_id) if d.doc_type is DocType.BANK_LETTER)
    assert _fields(session, bank.id)["iban"].normalised_value == "NL52GRBK0551027384"


def test_one_failing_file_does_not_stop_the_others(run):
    go, session = run
    request_id, _ = go(
        "01-clean-it-services",
        AnswerKeyLLM("01-clean-it-services", fail_for="Lumen_insurance_certificate.pdf"),
    )
    atts = {
        a.filename: a
        for a in session.scalars(select(Attachment).where(Attachment.request_id == request_id))
    }
    assert atts["Lumen_insurance_certificate.pdf"].status is AttachmentStatus.FAILED
    assert "model unavailable" in atts["Lumen_insurance_certificate.pdf"].error
    assert atts["Lumen_bank_confirmation.pdf"].status is AttachmentStatus.EXTRACTED
    assert {d.doc_type for d in _docs(session, request_id)} == {
        DocType.REGISTRATION_FORM,
        DocType.BANK_LETTER,
    }


def test_unknown_pages_become_skipped_documents(run):
    go, session = run

    class UnknownLLM(AnswerKeyLLM):
        def structured(self, role, messages, schema, **kw):
            if role == "classify":
                texts = self._texts(messages)
                n = int(re.search(r"\((\d+) page", texts[0]).group(1))
                return schema(
                    pages=[
                        {"page_number": p, "doc_type": "unknown", "confidence": 0.4, "reason": "?"}
                        for p in range(1, n + 1)
                    ]
                )
            return super().structured(role, messages, schema, **kw)

    request_id, llm = go("06-merged-pdf", UnknownLLM("06-merged-pdf"))
    docs = _docs(session, request_id)
    assert {d.status for d in docs} == {DocumentStatus.SKIPPED}
    assert not any(c.startswith("extract") for c in llm.calls)
    messages = [
        f.message for f in session.scalars(select(Finding).where(Finding.request_id == request_id))
    ]
    assert any("not a recognised document" in m for m in messages)
    assert any("No registration form found" in m for m in messages)


def test_a_claimed_request_is_not_processed_twice(run, uow):
    go, _ = run
    request_id, _ = go("06-merged-pdf")
    with uow:
        assert claim_request(uow, request_id) is False
