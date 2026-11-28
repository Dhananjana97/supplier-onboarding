import pytest
from pydantic import BaseModel

from onboarding.domain.exceptions import LLMError, LLMRefusal


class Answer(BaseModel):
    value: str


def test_fake_llm_returns_queued_replies_in_order_and_records_calls(fake_llm):
    fake_llm.queue("gate", "yes", "no")
    assert fake_llm.text("gate", [{"role": "user", "content": "a"}]) == "yes"
    assert fake_llm.text("gate", [{"role": "user", "content": "b"}], system="s") == "no"
    assert [c["role"] for c in fake_llm.calls] == ["gate", "gate"]
    assert fake_llm.calls[1]["system"] == "s"


def test_fake_llm_structured_checks_schema(fake_llm):
    fake_llm.queue("extract", Answer(value="42"))
    assert fake_llm.structured("extract", [], Answer) == Answer(value="42")
    fake_llm.queue("extract", "not a model")
    with pytest.raises(TypeError):
        fake_llm.structured("extract", [], Answer)


def test_fake_llm_raises_queued_exception_and_when_empty(fake_llm):
    fake_llm.queue("chat", LLMRefusal("no"))
    with pytest.raises(LLMRefusal):
        fake_llm.text("chat", [])
    with pytest.raises(LLMError):
        fake_llm.text("chat", [])


def test_fake_embedder_is_deterministic_normalised_and_sized(fake_embedder):
    a1, a2 = fake_embedder.embed_documents(["alpha", "alpha"])
    b = fake_embedder.embed_query("beta")
    assert a1 == a2 and a1 != b
    assert len(b) == 1536
    assert abs(sum(x * x for x in a1) - 1.0) < 1e-9


# ── in-memory unit of work: the same behaviour as the SQL one (test_repositories.py) ──


def _email(message_id="<m@test>"):
    from onboarding.domain.entities import Email

    return Email(message_id=message_id, from_address="a@x", raw_path="emails/x.eml")


def test_memory_uow_keeps_only_what_is_committed():
    from tests.fakes import InMemoryUnitOfWork

    uow = InMemoryUnitOfWork()
    kept, dropped = _email("<kept@test>"), _email("<dropped@test>")
    with uow:
        uow.emails.add(kept)
        uow.commit()
        uow.emails.add(dropped)
    with uow:
        assert uow.emails.get(kept.id) == kept and uow.emails.get(dropped.id) is None


def test_memory_uow_saves_a_change_only_through_update():
    from onboarding.domain.enums import EmailStatus
    from tests.fakes import InMemoryUnitOfWork

    uow = InMemoryUnitOfWork()
    email = _email()
    with uow:
        uow.emails.add(email)
        uow.commit()
    with uow:
        uow.emails.get(email.id).status = EmailStatus.FAILED  # a copy: not saved
        uow.commit()
        assert uow.emails.get(email.id).status is EmailStatus.RECEIVED
        stored = uow.emails.get(email.id)
        stored.status = EmailStatus.FLAGGED
        uow.emails.update(stored)
        uow.commit()
    assert uow.stored(type(email))[0].status is EmailStatus.FLAGGED


def test_memory_uow_rollback_duplicates_and_claim():
    from onboarding.domain.entities import OnboardingRequest
    from onboarding.domain.exceptions import DuplicateEmail
    from tests.fakes import InMemoryUnitOfWork

    uow = InMemoryUnitOfWork()
    email = _email()
    request = OnboardingRequest(email_id=email.id)
    with uow:
        uow.emails.add(email)
        uow.requests.add(request)
        uow.commit()
        with pytest.raises(DuplicateEmail):
            uow.emails.add(_email())
        assert uow.requests.claim(request.id) is True
        assert uow.requests.claim(request.id) is False
        uow.rollback()  # back to the committed state: the claim is undone
        assert uow.requests.claim(request.id) is True
    with pytest.raises(RuntimeError):
        uow.commit()  # outside `with`


def test_memory_storage_missing_key_raises_file_not_found():
    import pytest

    from tests.fakes import MemoryStorage

    with pytest.raises(FileNotFoundError):
        MemoryStorage().read("nothing")
