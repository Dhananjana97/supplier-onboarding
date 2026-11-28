"""What the web routes need from outside (D-R4): templates, database sessions, units of work,
the dispatcher and the providers — all built by `presentation/bootstrap.py`.

Routes call these through the module (`dependencies.unit_of_work()`), so tests replace them in
one place: replacing `session_factory` moves every unit of work and query onto the test database.
"""

from pathlib import Path

from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session, sessionmaker

from onboarding.application.queries.interfaces import KnowledgeSearch
from onboarding.domain.interfaces.unit_of_work import UnitOfWork
from onboarding.presentation import bootstrap
from onboarding.presentation.web import views

WEB_DIR = Path(__file__).parent

templates = Jinja2Templates(directory=WEB_DIR / "templates")
templates.env.filters["tone"] = views.tone
templates.env.filters["label"] = views.label


def session_factory() -> sessionmaker[Session]:
    return bootstrap.session_factory()


def unit_of_work() -> UnitOfWork:
    return bootstrap.unit_of_work(session_factory())


def knowledge_search() -> KnowledgeSearch:
    return bootstrap.knowledge_search(session_factory())


def dispatcher():
    return bootstrap.dispatcher()
