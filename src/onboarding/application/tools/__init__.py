"""Tool registry (T14, P1): every module in this package exports `TOOL`; the agent gets
`all_tools()`. Adding a tool = one new module, no change to the agent."""

import importlib
import pkgutil
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel

from onboarding.application.queries.interfaces import KnowledgeSearch
from onboarding.domain.interfaces.embedder import Embedder
from onboarding.domain.interfaces.unit_of_work import UnitOfWork


@dataclass(frozen=True)
class ToolContext:
    """What a tool may use: the caller's open unit of work, the embedder and the KB search."""

    uow: UnitOfWork
    embedder: Embedder
    knowledge: KnowledgeSearch


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    input_model: type[BaseModel]
    run: Callable[[ToolContext, BaseModel], Any]

    def definition(self) -> dict[str, Any]:
        """Anthropic tool definition."""
        return {
            "name": self.name,
            "description": self.description,
            "input_schema": self.input_model.model_json_schema(),
        }

    def call(self, context: ToolContext, arguments: dict[str, Any]) -> Any:
        return self.run(context, self.input_model.model_validate(arguments))


def all_tools() -> dict[str, Tool]:
    tools: dict[str, Tool] = {}
    for info in pkgutil.iter_modules(__path__):
        module = importlib.import_module(f"{__name__}.{info.name}")
        tool = getattr(module, "TOOL", None)
        if isinstance(tool, Tool):
            tools[tool.name] = tool
    return tools
