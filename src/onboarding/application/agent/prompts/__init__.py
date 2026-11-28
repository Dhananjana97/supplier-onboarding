"""Prompt texts, one file per call site (classify, extract, retry, agent, chat)."""

from functools import cache
from pathlib import Path

PROMPTS = Path(__file__).parent


@cache
def prompt(name: str) -> str:
    return (PROMPTS / f"{name}.txt").read_text()
