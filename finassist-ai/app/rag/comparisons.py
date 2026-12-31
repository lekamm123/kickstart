"""Side-by-side tables for questions that compare two or more things.

The rows are written in ``data/comparisons.yaml`` from the articles they name. A table is
offered only when those articles were also retrieved, so its citations are always real.
"""

from __future__ import annotations

import re
from collections.abc import Collection
from functools import lru_cache
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

COMPARISONS = Path("data/comparisons.yaml")

_COMPARING = re.compile(r"\b(?:differ\w*|compar\w+|versus|vs|or|better|between)\b", re.IGNORECASE)


class Item(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1)
    words: list[str] = Field(min_length=1)

    def named_in(self, question: str) -> bool:
        return any(
            re.search(rf"(?<!\w){re.escape(w)}(?!\w)", question, re.IGNORECASE) for w in self.words
        )


class Comparison(BaseModel):
    model_config = ConfigDict(extra="forbid")

    articles: list[str] = Field(min_length=1)
    items: list[Item] = Field(min_length=2)
    rows: dict[str, list[str]] = Field(min_length=1)

    @model_validator(mode="after")
    def _one_cell_for_each_item(self) -> Comparison:
        if any(len(cells) != len(self.items) for cells in self.rows.values()):
            raise ValueError(f"each row of {self.articles} needs {len(self.items)} cells")
        return self

    def table(self, question: str) -> str | None:
        """Markdown with a column for each item the question names, if it names two."""
        shown = [i for i, item in enumerate(self.items) if item.named_in(question)]
        if len(shown) < 2:
            return None
        lines = [["", *(f"**{self.items[i].name}**" for i in shown)], ["---"] * (len(shown) + 1)]
        lines += [
            [f"**{label}**", *(cells[i] for i in shown)] for label, cells in self.rows.items()
        ]
        return "\n".join(f"| {' | '.join(cells)} |" for cells in lines)


@lru_cache
def comparisons() -> list[Comparison]:
    entries = yaml.safe_load(COMPARISONS.read_text(encoding="utf-8"))
    return [Comparison.model_validate(entry) for entry in entries]


def comparison_table(question: str, retrieved: Collection[str]) -> tuple[str, list[str]] | None:
    """The table that answers a comparing question, and the articles it comes from."""
    if not _COMPARING.search(question):
        return None
    for entry in comparisons():
        if set(entry.articles) <= set(retrieved) and (table := entry.table(question)):
            return table, entry.articles
    return None
