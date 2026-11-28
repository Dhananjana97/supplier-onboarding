"""What the use cases need from the outside world, as small interfaces (T55).

The application layer may not import Celery; the worker and web layers pass in a Dispatcher
that sends the real queue messages.
"""

import uuid
from typing import Protocol


class Dispatcher(Protocol):
    def process_email(self, email_id: uuid.UUID) -> None: ...

    def process_request(self, request_id: uuid.UUID) -> None: ...
