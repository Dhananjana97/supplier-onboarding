"""Records the queue messages a use case would send."""

import uuid


class FakeDispatcher:
    def __init__(self) -> None:
        self.emails: list[uuid.UUID] = []
        self.requests: list[uuid.UUID] = []

    def process_email(self, email_id: uuid.UUID) -> None:
        self.emails.append(email_id)

    def process_request(self, request_id: uuid.UUID) -> None:
        self.requests.append(request_id)
