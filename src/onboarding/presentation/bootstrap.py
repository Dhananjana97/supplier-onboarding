"""Composition root (D-R4): the one place that knows which adapter backs each interface.

Entry points (web routes, Celery tasks, the intake watcher, the CLIs) ask this module for what
the use cases need; use cases never build an adapter themselves. No DI library — plain functions.
"""

from collections.abc import Callable
from pathlib import Path
from types import ModuleType

from sqlalchemy.orm import Session

from onboarding.application.evaluation.runner import PipelineDeps
from onboarding.application.queries.interfaces import (
    CaseQueries,
    DashboardQueries,
    EmailLiveQueries,
    InboxQueries,
    KnowledgeSearch,
)
from onboarding.domain.interfaces.dispatcher import Dispatcher
from onboarding.domain.interfaces.embedder import Embedder
from onboarding.domain.interfaces.llm import LLM
from onboarding.domain.interfaces.mailbox import MailboxClient
from onboarding.domain.interfaces.readers import DocumentReader, EmlParser
from onboarding.domain.interfaces.storage import FileStorage
from onboarding.domain.interfaces.unit_of_work import UnitOfWork
from onboarding.infrastructure.config import Settings, get_settings
from onboarding.infrastructure.database.connection import sync_sessionmaker
from onboarding.infrastructure.database.queries.case import SqlCaseQueries
from onboarding.infrastructure.database.queries.dashboard import SqlDashboardQueries
from onboarding.infrastructure.database.queries.email_live import SqlEmailLiveQueries
from onboarding.infrastructure.database.queries.inbox import SqlInboxQueries
from onboarding.infrastructure.database.queries.knowledge_search import SqlKnowledgeSearch
from onboarding.infrastructure.database.unit_of_work import SqlAlchemyUnitOfWork
from onboarding.infrastructure.document_types import get_document_schemas
from onboarding.infrastructure.eml_reader import parse_eml
from onboarding.infrastructure.gate_config import get_keywords
from onboarding.infrastructure.kb_sources import get_confidence_rules, get_policy_rules
from onboarding.infrastructure.llm.client import get_llm
from onboarding.infrastructure.llm.embeddings import get_embedder
from onboarding.infrastructure.readers import read_file
from onboarding.infrastructure.storage import LocalStorage

SessionFactory = Callable[[], Session]

# What the use cases are handed for reading files and emails
document_reader: DocumentReader = read_file
eml_parser: EmlParser = parse_eml


def session_factory() -> SessionFactory:
    return sync_sessionmaker()


def unit_of_work(sessions: SessionFactory | None = None) -> UnitOfWork:
    return SqlAlchemyUnitOfWork(sessions or session_factory())


def uow_factory(sessions: SessionFactory | None = None) -> Callable[[], UnitOfWork]:
    sessions = sessions or session_factory()
    return lambda: SqlAlchemyUnitOfWork(sessions)


def knowledge_search(sessions: SessionFactory | None = None) -> KnowledgeSearch:
    return SqlKnowledgeSearch(sessions or session_factory())


def inbox_queries(sessions: SessionFactory | None = None) -> InboxQueries:
    return SqlInboxQueries(sessions or session_factory())


def dashboard_queries(sessions: SessionFactory | None = None) -> DashboardQueries:
    return SqlDashboardQueries(sessions or session_factory())


def email_queries(sessions: SessionFactory | None = None) -> EmailLiveQueries:
    return SqlEmailLiveQueries(sessions or session_factory())


def case_queries(sessions: SessionFactory | None = None) -> CaseQueries:
    return SqlCaseQueries(sessions or session_factory())


def storage(root: Path | None = None) -> FileStorage:
    return LocalStorage(root or get_settings().storage_dir)


def llm() -> LLM:
    return get_llm()


def embedder() -> Embedder:
    return get_embedder()


def mailbox_connector(settings: Settings) -> Callable[[], MailboxClient]:
    """Opens the IMAP mailbox from the settings (Gmail intake); each call is a new connection."""
    from onboarding.infrastructure.mailbox.imap import ImapMailbox

    def connect() -> MailboxClient:
        return ImapMailbox.connect(
            host=settings.imap_host,
            port=settings.imap_port,
            user=settings.imap_user or "",
            password=settings.imap_password.get_secret_value() if settings.imap_password else "",
            folder=settings.imap_folder,
            timeout=settings.imap_timeout_seconds,
        )

    return connect


def health_probes() -> ModuleType:
    """Database, broker and worker checks for /health and the system page."""
    from onboarding.infrastructure import health  # lazily: imports the Celery app

    return health


def kb_sources() -> tuple[str, list[dict[str, str]]]:
    """The policy (Markdown) and supplier list (CSV rows) the knowledge base is loaded from."""
    from onboarding.infrastructure.kb_sources import read_policy, read_suppliers

    settings = get_settings()
    return read_policy(settings.kb_policy_path), read_suppliers(settings.kb_suppliers_csv)


def evaluation() -> ModuleType:
    """Eval database and recorded / live providers for the accuracy run (Phase 9)."""
    from onboarding.infrastructure import evaluation_setup  # lazily: provider SDKs, alembic

    return evaluation_setup


def redacting(llm: LLM) -> LLM:
    """Wraps an LLM so no IBAN leaves in text (T71, T72)."""
    from onboarding.infrastructure.llm.redacting import RedactingLLM

    return RedactingLLM(llm)


def dispatcher() -> Dispatcher:
    from onboarding.infrastructure.queue.celery_dispatcher import (  # lazily: needs the broker
        CeleryDispatcher,
    )

    return CeleryDispatcher()


def confidence_rules():
    return get_confidence_rules()


def pipeline(
    sessions: SessionFactory | None = None,
    *,
    llm_: LLM | None = None,
    embedder_: Embedder | None = None,
) -> PipelineDeps:
    """Everything `process_request` and the in-process runner need."""
    sessions = sessions or session_factory()
    return PipelineDeps(
        uow_factory=uow_factory(sessions),
        llm=llm_ or llm(),
        embedder=embedder_ or embedder(),
        search=knowledge_search(sessions),
        schemas=get_document_schemas(),
        keywords=get_keywords(),
        read_file=document_reader,
        parse_email=eml_parser,
        rules=get_policy_rules(),
        confidence_rules=get_confidence_rules(),
    )
