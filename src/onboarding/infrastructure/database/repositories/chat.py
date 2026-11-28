import uuid

from sqlalchemy import select

from onboarding.domain.entities import ChatMessage
from onboarding.infrastructure.database import models
from onboarding.infrastructure.database.repositories._base import SqlRepository


class SqlChatRepository(SqlRepository):
    def get(self, message_id: uuid.UUID) -> ChatMessage | None:
        return self._get(ChatMessage, message_id)

    def for_request(self, request_id: uuid.UUID) -> list[ChatMessage]:
        query = (
            select(models.ChatMessage)
            .where(models.ChatMessage.request_id == request_id)
            .order_by(models.ChatMessage.created_at)
        )
        return self._list(ChatMessage, query)

    def add(self, message: ChatMessage) -> None:
        self._add(message)
