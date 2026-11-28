import uuid

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from onboarding.domain.entities import Email
from onboarding.domain.exceptions import DuplicateEmail
from onboarding.infrastructure.database import models
from onboarding.infrastructure.database.mappers import to_row
from onboarding.infrastructure.database.repositories._base import SqlRepository


class SqlEmailRepository(SqlRepository):
    def get(self, email_id: uuid.UUID) -> Email | None:
        return self._get(Email, email_id)

    def id_by_message_id(self, message_id: str) -> uuid.UUID | None:
        return self.session.scalar(
            select(models.Email.id).where(models.Email.message_id == message_id)
        )

    def add(self, email: Email) -> None:
        # In a savepoint, so a duplicate Message-ID undoes only this insert
        try:
            with self.session.begin_nested():
                self.session.add(to_row(email))
        except IntegrityError as e:
            raise DuplicateEmail(email.message_id) from e

    def update(self, email: Email) -> None:
        self._update(email)
