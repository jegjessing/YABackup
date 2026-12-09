"""Built-in user guides (Markdown files in this package)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from importlib import resources

_META = re.compile(r"<!--\s*(.*?)\s*-->", re.DOTALL)
LEVELS = ("Beginner", "Intermediate", "Advanced", "All levels")


@dataclass(frozen=True)
class Guide:
    slug: str
    title: str
    level: str
    order: int
    keywords: tuple[str, ...]
    body: str  # Markdown without the title line and metadata comment

    def matches(self, text: str) -> bool:
        text = text.strip().lower()
        if not text:
            return True
        haystack = " ".join([self.title, " ".join(self.keywords), self.body]).lower()
        return all(word in haystack for word in text.split())


def parse_guide(slug: str, text: str) -> Guide:
    lines = text.strip().splitlines()
    if not lines or not lines[0].startswith("# "):
        raise ValueError(f"Guide '{slug}' must start with a '# Title' line.")
    title = lines[0][2:].strip()
    meta: dict[str, str] = {}
    match = _META.search(text)
    if match:
        for part in match.group(1).split(";"):
            key, _, value = part.partition(":")
            meta[key.strip().lower()] = value.strip()
    body = _META.sub("", "\n".join(lines[1:]), count=1).strip()
    level = meta.get("level", "All levels")
    if level not in LEVELS:
        raise ValueError(f"Guide '{slug}' has unknown level '{level}'.")
    keywords = tuple(k.strip() for k in meta.get("keywords", "").split(",") if k.strip())
    return Guide(slug, title, level, int(meta.get("order", 50)), keywords, body)


@lru_cache(maxsize=1)
def all_guides() -> tuple[Guide, ...]:
    folder = resources.files(__name__)
    guides = [
        parse_guide(entry.name.removesuffix(".md"), entry.read_text(encoding="utf-8"))
        for entry in folder.iterdir()
        if entry.name.endswith(".md")
    ]
    return tuple(sorted(guides, key=lambda g: (g.order, g.title)))


def guide(slug: str) -> Guide:
    for item in all_guides():
        if item.slug == slug:
            return item
    raise KeyError(f"No guide named '{slug}'.")


def linked_slugs(body: str) -> list[str]:
    return re.findall(r"\(guide:([a-z0-9-]+)\)", body)
