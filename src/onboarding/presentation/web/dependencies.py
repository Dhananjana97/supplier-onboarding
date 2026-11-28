"""What the web routes need from outside (D-R4): templates, database sessions, units of work,
the read-model queries, the dispatcher and the providers — all built by `presentation/bootstrap.py`.

Routes call these through the module (`dependencies.unit_of_work()`), so tests replace them in
one place: replacing `session_factory` moves every unit of work and query onto the test database.
"""

from pathlib import Path

from fastapi.templating import Jinja2Templates

from onboarding.application.queries.interfaces import (
    CaseQueries,
    DashboardQueries,
    EmailLiveQueries,
    InboxQueries,
    KnowledgeSearch,
)
from onboarding.domain.interfaces.storage import FileStorage
from onboarding.domain.interfaces.unit_of_work import UnitOfWork
from onboarding.presentation import bootstrap
from onboarding.presentation.web import view_helpers
from onboarding.presentation.web.downloads import opens_inline

WEB_DIR = Path(__file__).parent

templates = Jinja2Templates(directory=WEB_DIR / "templates")
templates.env.filters["tone"] = view_helpers.tone
templates.env.filters["label"] = view_helpers.label
templates.env.globals["opens_inline"] = opens_inline


def session_factory() -> bootstrap.SessionFactory:
    return bootstrap.session_factory()


def unit_of_work() -> UnitOfWork:
    return bootstrap.unit_of_work(session_factory())


def knowledge_search() -> KnowledgeSearch:
    return bootstrap.knowledge_search(session_factory())


def inbox_queries() -> InboxQueries:
    return bootstrap.inbox_queries(session_factory())


def dashboard_queries() -> DashboardQueries:
    return bootstrap.dashboard_queries(session_factory())


def email_queries() -> EmailLiveQueries:
    return bootstrap.email_queries(session_factory())


def case_queries() -> CaseQueries:
    return bootstrap.case_queries(session_factory())


def storage() -> FileStorage:
    return bootstrap.storage()


def dispatcher():
    return bootstrap.dispatcher()
