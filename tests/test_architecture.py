"""Layer rules (T55), checked by reading the import statements of each module.

- domain/ is pure: no database, LLM, broker, web or tracing libraries, and no other
  project layer.
- application/ uses domain/ only: no infrastructure/, database, web, broker or LLM SDKs, and not
  the entry points (presentation/).
- infrastructure/ never imports presentation/.
"""

import ast
import sys
from pathlib import Path

import pytest

SRC = Path(__file__).parent.parent / "src" / "onboarding"

DOMAIN_FORBIDDEN = {
    "sqlalchemy",
    "alembic",
    "psycopg",
    "pgvector",
    "anthropic",
    "openai",
    "langsmith",
    "langchain",
    "langchain_core",
    "langchain_anthropic",
    "langgraph",
    "celery",
    "kombu",
    "fastapi",
    "starlette",
    "httpx",
    "requests",
    "onboarding.infrastructure",
    "onboarding.application",
    "onboarding.presentation",
}
APPLICATION_FORBIDDEN = {
    "onboarding.presentation",
    "onboarding.infrastructure",  # use cases get adapters through domain/interfaces (step 5)
    "sqlalchemy",
    "fastapi",
    "starlette",
    "celery",
    "anthropic",
    "openai",
}
# Not moved to read models yet (refactor step 6); this list must only shrink
APPLICATION_NOT_YET_CLEAN = {"application/evaluation/collect.py"}
# Adapters never reach into the entry points (refactor step 1)
INFRASTRUCTURE_FORBIDDEN = {"onboarding.presentation"}
# The sample-data generator is a dev tool: the system never depends on it (Phase 2)
SYSTEM_FORBIDDEN = {"sample_data"}


def _imports(path: Path) -> set[str]:
    names: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            names.add(node.module)
    return names


def _violations(layer: str, forbidden: set[str], skip: set[str] = frozenset()) -> list[str]:
    found = []
    for path in sorted((SRC / layer).rglob("*.py")):
        if str(path.relative_to(SRC)) in skip:
            continue
        for name in _imports(path):
            if any(name == f or name.startswith(f + ".") for f in forbidden):
                found.append(f"{path.relative_to(SRC)} imports {name}")
    return found


@pytest.mark.parametrize(
    ("layer", "forbidden"),
    [
        ("domain", DOMAIN_FORBIDDEN),
        ("application", APPLICATION_FORBIDDEN),
        ("infrastructure", INFRASTRUCTURE_FORBIDDEN),
    ],
)
def test_layer_imports(layer, forbidden):
    skip = APPLICATION_NOT_YET_CLEAN if layer == "application" else frozenset()
    assert _violations(layer, forbidden, skip) == []


def test_system_never_imports_sample_data():
    found = [
        f"{path.relative_to(SRC)} imports {name}"
        for path in sorted(SRC.rglob("*.py"))
        for name in _imports(path)
        if any(name == f or name.startswith(f + ".") for f in SYSTEM_FORBIDDEN)
    ]
    assert found == []


def test_checker_catches_a_forbidden_import(tmp_path, monkeypatch):
    (tmp_path / "domain").mkdir()
    (tmp_path / "domain" / "bad.py").write_text("from sqlalchemy import select\n")
    monkeypatch.setattr(sys.modules[__name__], "SRC", tmp_path)
    assert _violations("domain", DOMAIN_FORBIDDEN) == ["domain/bad.py imports sqlalchemy"]
