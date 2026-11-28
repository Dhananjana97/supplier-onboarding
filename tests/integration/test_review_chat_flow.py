"""Phase 7 against real Postgres: approve / reject / correct with their rules and decision rows,
approval adding or updating the supplier and its KB chunk, embedding failure, and the case chat
(scripted LLM: tool call, streamed answer with a split placeholder, citation checks, history)."""

import itertools
import uuid
from datetime import date
from pathlib import Path

import pytest
from sqlalchemy import func, select

from onboarding.application.use_cases import chat_about_case as chat
from onboarding.application.use_cases import review_case as review
from onboarding.application.use_cases.load_knowledge_base import load_kb
from onboarding.domain.enums import ChatRole, DecisionAction, KbKind, RequestStatus
from onboarding.domain.interfaces.llm import ToolTurn
from onboarding.infrastructure.database.models import (
    ChatMessage,
    Decision,
    Document,
    ExtractedField,
    KbChunk,
    OnboardingRequest,
    Supplier,
)
from onboarding.infrastructure.kb_sources import read_policy, read_suppliers
from onboarding.infrastructure.llm.redacting import RedactingLLM
from tests.fakes import FakeEmbedder
from tests.integration.test_extraction_flow import AnswerKeyLLM
from tests.integration.test_kb_checks import _process, _search, _uow

pytestmark = pytest.mark.integration
ROOT = Path(__file__).resolve().parents[2]
OFFICER = "Demo Officer"


@pytest.fixture
def kb(db_session):
    load_kb(
        _uow(db_session), FakeEmbedder(),
        read_policy(ROOT / "sample_data/policy/supplier-onboarding-policy.md"),
        read_suppliers(ROOT / "sample_data/suppliers.csv"),
    )  # fmt: skip
    return db_session


def _decisions(session, request_id):
    return session.scalars(
        select(Decision).where(Decision.request_id == request_id).order_by(Decision.created_at)
    ).all()


def _field(session, request_id, name):
    return session.scalar(
        select(ExtractedField)
        .join(Document)
        .where(Document.request_id == request_id, ExtractedField.name == name)
    )


def test_approve_fast_track_adds_the_supplier_and_its_chunk(kb, tmp_path):
    request_id = _process(kb, tmp_path, "01-clean-it-services", AnswerKeyLLM)
    before = kb.scalar(select(func.count()).select_from(Supplier))
    supplier = review.approve(
        _uow(kb), request_id, officer=OFFICER, note=None, embedder=FakeEmbedder()
    )
    assert kb.scalar(select(func.count()).select_from(Supplier)) == before + 1
    assert (supplier.name, supplier.iban, supplier.registration_number) == (
        "Lumen Data Systems B.V.", "NL61NHVB0417290531", "74120385",
    )  # fmt: skip
    assert supplier.onboarded_on == date.today() and supplier.source_request_id == request_id
    chunk = kb.scalar(
        select(KbChunk).where(KbChunk.kind == KbKind.SUPPLIER, KbChunk.ref == str(supplier.id))
    )
    assert chunk and "NL61" not in chunk.text
    assert kb.get(OnboardingRequest, request_id).status is RequestStatus.APPROVED
    assert [(d.action, d.officer) for d in _decisions(kb, request_id)] == [
        (DecisionAction.APPROVE, OFFICER)
    ]
    with pytest.raises(review.ReviewError, match="final"):  # P2: no second decision
        review.reject(_uow(kb), request_id, officer=OFFICER, note="changed my mind")


def test_missing_bank_letter_blocks_approval_but_correct_and_reject_work(kb, tmp_path):
    request_id = _process(kb, tmp_path, "02-messy-cleaning-contractor", AnswerKeyLLM)
    with pytest.raises(review.ReviewError, match="mandatory document is missing"):
        review.approve(_uow(kb), request_id, officer=OFFICER, note="ok", embedder=FakeEmbedder())
    field = _field(kb, request_id, "contact_phone")
    with pytest.raises(review.ReviewError, match="note is required"):
        review.correct_field(
            _uow(kb), request_id, field.id, officer=OFFICER, value="+31 6 4127 9930", note=None
        )
    review.correct_field(
        _uow(kb),
        request_id,
        field.id,
        officer=OFFICER,
        value="+31 6 4127 9930",
        note="International format",
    )
    kb.expire_all()
    field = _field(kb, request_id, "contact_phone")
    assert (
        field.value == "06 4127 9930" and field.corrected_value == "+31 6 4127 9930"
    )  # original kept
    assert field.corrected_by == OFFICER and field.correction_note == "International format"
    assert (
        kb.get(OnboardingRequest, request_id).status is RequestStatus.NEEDS_ATTENTION
    )  # B35: no re-run
    with pytest.raises(review.ReviewError, match="note is required"):
        review.reject(_uow(kb), request_id, officer=OFFICER, note=" ")
    review.reject(
        _uow(kb), request_id, officer=OFFICER, note="Ask for the bank letter and higher cover"
    )
    actions = [(d.action, d.note) for d in _decisions(kb, request_id)]
    assert (
        actions[0][0] is DecisionAction.CORRECT
        and "'06 4127 9930' → '+31 6 4127 9930'" in actions[0][1]
    )
    assert actions[1] == (DecisionAction.REJECT, "Ask for the bank letter and higher cover")


def test_correcting_a_field_that_was_null(kb, tmp_path):
    request_id = _process(kb, tmp_path, "02-messy-cleaning-contractor", AnswerKeyLLM)
    field = _field(kb, request_id, "trading_name")
    assert field.value is None  # not on the scanned form
    review.correct_field(
        _uow(kb), request_id, field.id, officer=OFFICER, value="Brightside", note="Seen on invoice"
    )
    kb.expire_all()
    assert _field(kb, request_id, "trading_name").corrected_value == "Brightside"


def test_approving_a_matched_supplier_updates_it_and_needs_a_note(kb, tmp_path):
    # make case 1 look like an existing supplier with an old IBAN (D-P7e), documents complete
    kb.add(
        Supplier(name="Lumen Data B.V.", registration_number="74120385", iban="NL47GRBK0918273645")
    )
    kb.commit()
    request_id = _process(kb, tmp_path, "01-clean-it-services", AnswerKeyLLM)
    assert kb.get(OnboardingRequest, request_id).status is RequestStatus.HIGH_RISK
    count = kb.scalar(select(func.count()).select_from(Supplier))
    with pytest.raises(review.ReviewError, match="note is required"):
        review.approve(_uow(kb), request_id, officer=OFFICER, note=None, embedder=FakeEmbedder())
    supplier = review.approve(
        _uow(kb),
        request_id,
        officer=OFFICER,
        note="Verified new IBAN by phone with known contact",
        embedder=FakeEmbedder(),
    )
    assert kb.scalar(select(func.count()).select_from(Supplier)) == count  # no new row
    assert supplier.name == "Lumen Data Systems B.V." and supplier.iban == "NL61NHVB0417290531"
    note = _decisions(kb, request_id)[-1].note
    assert (
        note.startswith("Verified new IBAN by phone")
        and "iban: NL47GRBK0918273645 → NL61NHVB0417290531" in note
    )


class BrokenEmbedder(FakeEmbedder):
    def embed_documents(self, texts):
        raise RuntimeError("provider down")


def test_embedding_failure_keeps_the_approval(kb, tmp_path):
    request_id = _process(kb, tmp_path, "06-merged-pdf", AnswerKeyLLM)
    supplier = review.approve(
        _uow(kb), request_id, officer=OFFICER, note=None, embedder=BrokenEmbedder()
    )
    assert kb.get(OnboardingRequest, request_id).status is RequestStatus.APPROVED
    assert kb.get(Supplier, supplier.id) is not None
    assert (
        kb.scalar(select(KbChunk).where(KbChunk.ref == str(supplier.id))) is None
    )  # added by next kb load
    second = load_kb(
        _uow(kb),
        FakeEmbedder(),
        read_policy(ROOT / "sample_data/policy/supplier-onboarding-policy.md"),
        [],
    )
    assert second["suppliers"].startswith("loaded")
    assert kb.scalar(select(KbChunk).where(KbChunk.ref == str(supplier.id))) is not None


# ── chat ────────────────────────────────────────────────────────────────────────


class ChatLLM(AnswerKeyLLM):
    """Pipeline answers from the answer key; in the chat: one supplier search, then a streamed
    answer with a split IBAN placeholder, one valid and one invalid citation."""

    def __init__(self, case_id):
        super().__init__(case_id)
        self.chat_turn = 0
        self.stream_seen = None

    def tools(self, role, messages, tools, *, system="", max_tokens=0):
        if role != "chat":
            return super().tools(role, messages, tools, system=system, max_tokens=max_tokens)
        self.chat_turn += 1
        if self.chat_turn == 1:
            return ToolTurn(
                "tool_use",
                [
                    {
                        "type": "tool_use",
                        "id": "c1",
                        "name": "search_policy",
                        "input": {"query": "bank change"},
                    }
                ],
            )
        return ToolTurn("end_turn", [{"type": "text", "text": "draft"}])

    def stream(self, role, messages, *, system="", max_tokens=0, tools=None):
        self.stream_seen = (system, messages, tools)
        yield from [
            "High risk: bank details changed to [IBA",
            "N_1] ",
            "[[policy:§4.3]] [[policy:§99]].",
        ]


def test_chat_streams_restores_ibans_and_checks_citations(kb, tmp_path):
    llm = ChatLLM("03-existing-supplier-new-iban")
    request_id = _process(kb, tmp_path, "03-existing-supplier-new-iban", lambda c: llm)
    message_id = chat.ask(_uow(kb), request_id, "Why is this High risk?")
    events = list(
        chat.answer(
            _uow(kb),
            request_id,
            message_id,
            llm=RedactingLLM(llm),
            embedder=FakeEmbedder(),
            search=_search(kb),
        )
    )
    kinds = [e["type"] for e in events]
    assert kinds[0] == "tool" and kinds[-1] == "done" and "text" in kinds
    streamed = "".join(e["text"] for e in events if e["type"] == "text")
    assert (
        "NL52 GRBK 0551 0273 84" in streamed and "[IBA" not in streamed
    )  # restored for the officer
    system, messages, tools = llm.stream_seen
    assert "NL52" not in system and "[IBAN_" in system  # the model only saw placeholders
    assert tools and messages[-1]["role"] == "user"
    done = events[-1]
    assert done["citations"] == [{"kind": "policy", "ref": "§4.3", "label": "§4.3 Bank details"}]
    assert done["unverified"] is True and "§99" not in done["content"]
    saved = kb.get(ChatMessage, uuid.UUID(done["message_id"]))
    assert (
        saved.role is ChatRole.ASSISTANT
        and saved.unverified
        and saved.citations == done["citations"]
    )


def test_chat_streams_each_search_while_the_agent_is_still_working(kb, tmp_path):
    llm = ChatLLM("03-existing-supplier-new-iban")
    request_id = _process(kb, tmp_path, "03-existing-supplier-new-iban", lambda c: llm)
    message_id = chat.ask(_uow(kb), request_id, "Why is this High risk?")
    events = chat.answer(
        _uow(kb), request_id, message_id,
        llm=RedactingLLM(llm), embedder=FakeEmbedder(), search=_search(kb),
    )  # fmt: skip
    first = next(events)
    assert first["type"] == "tool" and first["input"] == {"query": "bank change"}
    assert llm.chat_turn == 1  # shown before the model's next turn, not after the loop
    rest = list(events)
    assert llm.chat_turn == 2 and rest[-1]["type"] == "done"


def test_chat_history_is_capped_and_roles_alternate(kb, tmp_path):
    request_id = _process(kb, tmp_path, "01-clean-it-services", AnswerKeyLLM)
    for i in range(14):
        kb.add(
            ChatMessage(
                request_id=request_id,
                role=ChatRole.OFFICER if i % 2 == 0 else ChatRole.ASSISTANT,
                content=f"m{i}",
            )
        )
        kb.commit()
    message_id = chat.ask(_uow(kb), request_id, "latest?")
    with _uow(kb) as uow:
        history = chat._history(uow, request_id, uow.chat.get(message_id))
    assert history[0]["role"] == "user" and history[-1]["content"].endswith("latest?")
    assert all(a["role"] != b["role"] for a, b in itertools.pairwise(history))
    assert sum(1 for h in history for _ in h["content"].split("\n\n")) <= 10


def test_empty_question_is_refused(kb, tmp_path):
    request_id = _process(kb, tmp_path, "01-clean-it-services", AnswerKeyLLM)
    with pytest.raises(chat.ChatError):
        chat.ask(_uow(kb), request_id, "   ")
