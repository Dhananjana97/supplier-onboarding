"""Layer rules (T55), checked by reading the import statements of each module.

- domain/ is pure: no database, LLM, broker, web or tracing libraries, and no other
  project layer.
- application/ uses domain/ only: no infrastructure/, database, web, broker or LLM SDKs, and not
  the entry points (presentation/).
- infrastructure/ uses domain/ and the read-model contracts in application/queries/ (which it
  implements); never the use cases, the agent or presentation/.
- presentation/: only bootstrap.py (the composition root, D-R4) builds adapters. Every other
  entry-point module may take from infrastructure/ only the settings and the Celery app (its
  task decorator), and uses no database, migration or provider library itself.
"""

import ast
import sys
from pathlib import Path

import pytest

SRC = Path(__file__).parents[2] / "src" / "onboarding"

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
# Exceptions to the application rule; empty since refactor step 6
APPLICATION_NOT_YET_CLEAN: set[str] = set()
# Adapters never reach into the entry points (refactor step 1)
INFRASTRUCTURE_FORBIDDEN = {
    "onboarding.presentation",
    "onboarding.application.use_cases",
    "onboarding.application.agent",
    "onboarding.application.evaluation",
    "onboarding.application.steps",
}
PRESENTATION_ALLOWED_INFRASTRUCTURE = {
    "onboarding.infrastructure.config",
    "onboarding.infrastructure.queue.celery_app",
}
PRESENTATION_FORBIDDEN_LIBRARIES = {
    "sqlalchemy", "alembic", "psycopg", "pgvector", "anthropic", "openai", "langsmith", "imaplib",
}  # fmt: skip
COMPOSITION_ROOT = "presentation/bootstrap.py"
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


def test_only_the_composition_root_builds_adapters():
    found = []
    for path in sorted((SRC / "presentation").rglob("*.py")):
        if str(path.relative_to(SRC)) == COMPOSITION_ROOT:
            continue
        for name in _imports(path):
            adapter = name.startswith("onboarding.infrastructure") and not any(
                name == a or name.startswith(a + ".") for a in PRESENTATION_ALLOWED_INFRASTRUCTURE
            )
            library = name.split(".")[0] in PRESENTATION_FORBIDDEN_LIBRARIES
            if adapter or library:
                found.append(f"{path.relative_to(SRC)} imports {name}")
    assert found == []


def test_every_layer_folder_is_checked():
    assert {p.name for p in SRC.iterdir() if p.is_dir() and not p.name.startswith("_")} == {
        "domain", "application", "infrastructure", "presentation"
    }  # fmt: skip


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
