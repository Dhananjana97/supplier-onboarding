"""Officer review use case on the in-memory unit of work (D-R6): approve, reject, correct."""

import pytest

from onboarding.application.use_cases import review_case
from onboarding.domain.entities import Decision, KbChunk, OnboardingRequest, PipelineStep, Supplier
from onboarding.domain.enums import DecisionAction, KbKind, RequestStatus, StepStatus
from tests.fakes import FakeEmbedder
from tests.unit.application.conftest import build_case

OFFICER = "Demo Officer"


def _approve(uow, request_id, note=None, embedder=None):
    return review_case.approve(
        uow, request_id, officer=OFFICER, note=note, embedder=embedder or FakeEmbedder()
    )


def test_approving_adds_the_supplier_its_chunk_and_a_decision(uow):
    request = build_case(uow)
    supplier = _approve(uow, request.id)
    [stored] = uow.stored(Supplier)
    assert stored.id == supplier.id and stored.name == "Lumen Data Systems B.V."
    assert stored.iban == "NL61NHVB0417290531" and stored.source_request_id == request.id
    [chunk] = uow.stored(KbChunk)
    assert chunk.kind is KbKind.SUPPLIER and chunk.ref == str(supplier.id)
    assert "NL61" not in chunk.text  # no bank details in the knowledge base (D-P5c)
    assert uow.stored(OnboardingRequest)[0].status is RequestStatus.APPROVED
    [decision] = uow.stored(Decision)
    assert decision.action is DecisionAction.APPROVE and decision.officer == OFFICER
    assert uow.stored(PipelineStep)[-1].step == "approved"


def test_a_failed_mandatory_check_blocks_approval_and_saves_nothing(uow):
    request = build_case(uow, status=RequestStatus.NEEDS_ATTENTION, mandatory_failed=True)
    with pytest.raises(review_case.ReviewError, match="mandatory document is missing"):
        _approve(uow, request.id, note="ok")
    assert uow.stored(Supplier) == [] and uow.stored(Decision) == []
    assert uow.stored(OnboardingRequest)[0].status is RequestStatus.NEEDS_ATTENTION


def test_high_risk_needs_a_note_to_approve(uow):
    request = build_case(uow, status=RequestStatus.HIGH_RISK)
    with pytest.raises(review_case.ReviewError, match="note is required"):
        _approve(uow, request.id)
    _approve(uow, request.id, note="Verified by phone")
    assert uow.stored(Decision)[0].note == "Verified by phone"


def test_embedding_failure_keeps_the_approval(uow):
    class Broken(FakeEmbedder):
        def embed_documents(self, texts):
            raise RuntimeError("provider down")

    request = build_case(uow)
    _approve(uow, request.id, embedder=Broken())
    assert uow.stored(OnboardingRequest)[0].status is RequestStatus.APPROVED
    assert uow.stored(KbChunk) == []
    step = uow.stored(PipelineStep)[-1]
    assert step.status is StepStatus.FAILED and "provider down" in step.detail["knowledge_base"]


def test_reject_needs_a_note_and_is_final(uow):
    request = build_case(uow, status=RequestStatus.NEEDS_ATTENTION)
    with pytest.raises(review_case.ReviewError, match="note is required"):
        review_case.reject(uow, request.id, officer=OFFICER, note=" ")
    review_case.reject(uow, request.id, officer=OFFICER, note="Ask for the bank letter")
    assert uow.stored(OnboardingRequest)[0].status is RequestStatus.REJECTED
    with pytest.raises(review_case.ReviewError, match="final"):  # B20: no second decision
        _approve(uow, request.id, note="changed my mind")


def test_correcting_a_field_keeps_the_original(uow):
    request = build_case(uow, status=RequestStatus.NEEDS_ATTENTION)
    with uow:
        doc = uow.documents.documents(request.id)[0]
        field = next(f for f in uow.documents.fields(doc.id) if f.name == "vat_number")
    review_case.correct_field(
        uow, request.id, field.id, officer=OFFICER, value="NL859201734B02", note="Typo on form"
    )
    with uow:
        saved = uow.documents.get_field(field.id)
    assert saved.value == "NL859201734B01" and saved.corrected_value == "NL859201734B02"
    assert saved.corrected_by == OFFICER
    assert uow.stored(OnboardingRequest)[0].status is RequestStatus.NEEDS_ATTENTION  # B35
    assert uow.stored(Decision)[0].action is DecisionAction.CORRECT


def test_approval_status_reports_why_not(uow):
    request = build_case(uow, status=RequestStatus.PROCESSING)
    verdict = review_case.approval_status(uow, request.id)
    assert not verdict.ok and "processing" in verdict.reason
