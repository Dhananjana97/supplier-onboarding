"""What the web routes need from outside (D-R4): templates, database sessions, units of work,
the read-model queries, the dispatcher and the providers — all built by `presentation/bootstrap.py`.

Routes call these through the module (`dependencies.unit_of_work()`), so tests replace them in
one place: replacing `session_factory` moves every unit of work and query onto the test database.
"""

import hashlib
from functools import lru_cache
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

STATIC_DIR = WEB_DIR / "static"


@lru_cache(maxsize=32)
def _digest(path: Path, mtime_ns: int, size: int) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:10]


def asset_url(name: str) -> str:
    """`/static/<name>?v=<content hash>`: a changed file gets a new URL, so browsers never keep an
    old cached copy after a rebuild. Keyed on mtime and size, so an edit in dev shows up too."""
    path = STATIC_DIR / name
    stat = path.stat()
    return f"/static/{name}?v={_digest(path, stat.st_mtime_ns, stat.st_size)}"


templates = Jinja2Templates(directory=WEB_DIR / "templates")
templates.env.globals["asset_url"] = asset_url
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
