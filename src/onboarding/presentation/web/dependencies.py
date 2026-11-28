"""What the web routes need from outside: templates, database sessions, the dispatcher (D-R4).

Routes call these through the module (`dependencies.session_factory()`), so tests replace them in
one place.
"""

from pathlib import Path

from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session, sessionmaker

from onboarding.infrastructure.database.connection import sync_sessionmaker
from onboarding.presentation.web import views

WEB_DIR = Path(__file__).parent

templates = Jinja2Templates(directory=WEB_DIR / "templates")
templates.env.filters["tone"] = views.tone
templates.env.filters["label"] = views.label


def session_factory() -> sessionmaker[Session]:
    return sync_sessionmaker()


def dispatcher():
    from onboarding.infrastructure.queue.celery_dispatcher import (  # lazily: needs the broker
        CeleryDispatcher,
    )

    return CeleryDispatcher()
