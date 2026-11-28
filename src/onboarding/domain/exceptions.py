"""Errors that cross a contract: an adapter raises them, a use case catches them.

Use cases catch these without knowing which adapter is behind the interface.
"""


class LLMError(Exception):
    """The LLM call did not produce a usable answer."""


class LLMRefusal(LLMError):
    """The model declined the request (stop_reason == "refusal")."""


class ReadError(ValueError):
    """The file could not be read (T45: counts as done, becomes a finding)."""


class EmlError(ValueError):
    """The file is not a readable email (D-P3g)."""


class MailboxError(RuntimeError):
    """A mailbox command failed (the server's reply is in the message; no credentials)."""


class DuplicateEmail(Exception):
    """An email with the same Message-ID is already stored (it arrived twice at the same moment)."""
