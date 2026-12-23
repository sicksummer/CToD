"""Matching todos by title, notes and address for the search dialog."""

from .notes import OBJECT


def normalize_query(query: str) -> str:
    return str(query or "").strip()


def plain_notes(notes: str) -> str:
    return str(notes or "").replace(OBJECT, "")


# Where the search looks, in the order the dialog shows the tags (In title / In notes / In address);
# all by default. "address" is the todo's location. Same list in web/js/search.js.
SEARCH_FIELDS = ("title", "notes", "address")


def matches(query: str, title: str, notes: str, address: str = "", fields=SEARCH_FIELDS) -> bool:
    """Whether the query is in any of the given fields (none given: no match)."""
    needle = normalize_query(query).lower()
    if not needle:
        return False
    texts = {"title": str(title or ""), "notes": plain_notes(notes), "address": str(address or "")}
    return any(needle in texts[field].lower() for field in SEARCH_FIELDS if field in fields)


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
