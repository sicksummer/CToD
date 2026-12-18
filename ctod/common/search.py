"""Matching todos by title and notes for the search dialog."""

from .notes import OBJECT


def normalize_query(query: str) -> str:
    return str(query or "").strip()


def plain_notes(notes: str) -> str:
    return str(notes or "").replace(OBJECT, "")


def matches(query: str, title: str, notes: str) -> bool:
    needle = normalize_query(query).lower()
    if not needle:
        return False
    return needle in str(title or "").lower() or needle in plain_notes(notes).lower()


def make_snippet(text: str, query: str, length: int = 80, context: int = 30) -> str:
    plain = " ".join(plain_notes(text).split())
    if not plain:
        return ""
    needle = normalize_query(query).lower()
    index = plain.lower().find(needle) if needle else -1
    if index < 0:
        return plain if len(plain) <= length else plain[:length].rstrip() + "…"
    start = max(0, index - context)
    end = min(len(plain), index + len(needle) + context)
    prefix = "…" if start > 0 else ""
    suffix = "…" if end < len(plain) else ""
    return prefix + plain[start:end] + suffix
