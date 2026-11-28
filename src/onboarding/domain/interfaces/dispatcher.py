"""The work hand-off contract (T29): sends the id of a committed row to a queue."""

import uuid
from typing import Protocol


class Dispatcher(Protocol):
    def process_email(self, email_id: uuid.UUID) -> None: ...

    def process_request(self, request_id: uuid.UUID) -> None: ...
