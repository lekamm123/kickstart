"""Prompt loading: prompts live in version-controlled .md files (spec 6.4)."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from app.errors import FinAssistError

_PROMPT_DIR = Path(__file__).resolve().parent


@lru_cache
def load_prompt(name: str) -> str:
    """Load a prompt file by stem (e.g. 'supervisor' -> supervisor.md)."""
    path = _PROMPT_DIR / f"{name}.md"
    if not path.is_file():
        raise FinAssistError(f"prompt file not found: {path}")
    return path.read_text(encoding="utf-8")


def all_prompts() -> dict[str, str]:
    return {p.stem: p.read_text(encoding="utf-8") for p in _PROMPT_DIR.glob("*.md")}
