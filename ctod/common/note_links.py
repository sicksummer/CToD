"""Notes link runs and link helpers (no Qt, usable by the repository and the editors).

Links on the notes text are kept apart from it as JSON runs [start, end, href] over the notes
text (Python string indices). Runs saved while notes had text sizes [start, end, size, href] still
load; their size is ignored.

Older versions linked selected text itself. Such a link is shown as its text followed by a link
icon: a network address gets a network icon (LINK_NETWORK_ICON), other content a link icon
(LINK_COPY_ICON); the icon alone carries the link.
"""

import json
import re
from typing import Iterable, List, Sequence, Tuple, Union

# Icons of links inserted at the notes cursor: a network address and other content (copied).
LINK_NETWORK_ICON = "\U0001F6DC"
LINK_COPY_ICON = "\U0001F517"
_NETWORK_PREFIX_RE = re.compile(r"^(?:https?://|www\.)", re.IGNORECASE)
_DOMAIN_RE = re.compile(
    r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
    r"(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+"
    r"(?::\d{1,5})?(?:[/?#]\S*)?$"
)

# (start, end, href)
Run = Tuple[int, int, str]


def parse_format(text: str) -> List[Run]:
    """The link runs of a notes format; [] for "" or anything malformed."""
    try:
        data = json.loads(text) if text else []
    except (TypeError, ValueError):
        return []
    runs = []
    for item in data if isinstance(data, list) else []:
        try:
            start, end, href = (item[0], item[1], item[-1]) if len(item) in (3, 4) else item
            start, end = int(start), int(end)
        except (TypeError, ValueError):
            continue
        if end > start and isinstance(href, str) and href:
            runs.append((start, end, href))
    return runs


def dump_format(runs: Iterable[Run]) -> str:
    """A notes format from link runs (adjacent equal runs merged); "" without any."""
    merged: List[Run] = []
    for start, end, href in sorted(runs):
        if end <= start or not href:
            continue
        if merged and merged[-1][1] == start and merged[-1][2] == href:
            merged[-1] = (merged[-1][0], end, href)
        else:
            merged.append((start, end, href))
    return json.dumps([list(r) for r in merged], ensure_ascii=False, separators=(",", ":")) if merged else ""


def segments(text: str, fmt: Union[str, Sequence[Run]]) -> List[Run]:
    """The text cut into pieces (start, end, href) of one link (or none) each, covering all of it;
    runs reaching past the text are cut off."""
    runs = parse_format(fmt) if isinstance(fmt, str) else list(fmt)
    n = len(text)
    cuts = {0, n}
    for start, end, _href in runs:
        cuts.update((min(max(start, 0), n), min(max(end, 0), n)))
    points = sorted(cuts)
    out = []
    for a, b in zip(points, points[1:]):
        href = ""
        for start, end, run_href in runs:
            if start <= a and b <= end:
                href = run_href
        out.append((a, b, href))
    return out


def normalize_url(text: str) -> str:
    """A link address as typed, with https:// added when it names no scheme."""
    text = (text or "").strip()
    if not text:
        return ""
    if "://" in text or text.lower().startswith(("mailto:", "tel:")):
        return text
    return "https://" + text


def is_network_address(text: str) -> bool:
    """Whether text is a network address: http://, https:// or www. followed by something, or
    a domain such as example.com / example.com/path."""
    text = (text or "").strip()
    if not text or any(ch.isspace() for ch in text):
        return False
    if _NETWORK_PREFIX_RE.match(text):
        return True
    return bool(_DOMAIN_RE.match(text))


def normalize_link(text: str) -> str:
    """The stored target of an inserted link: a network address gets https:// when it has no
    scheme, other content is kept as typed (e.g. text or a path to copy)."""
    text = (text or "").strip()
    if not text:
        return ""
    if is_network_address(text):
        return text if re.match(r"^https?://", text, re.IGNORECASE) else "https://" + text
    return text


def link_icon(text: str) -> str:
    """The icon of an inserted link: 🛜 for a network address, 🔗 for other content."""
    return LINK_NETWORK_ICON if is_network_address(text) else LINK_COPY_ICON


def migrate_links(notes: str, fmt: str) -> Tuple[str, str]:
    """Convert old text links into icon links: the linked text is kept and the link icon is put
    right after it (the icon alone carries the link); runs that already are an icon link stay as
    they are. Returns (notes, format), unchanged when there is no old text link."""
    notes = notes or ""
    fmt = fmt or ""
    if not notes or not fmt:
        return notes, fmt
    changed = False
    out: List[str] = []
    runs: List[Run] = []
    pos = 0
    for start, end, href in segments(notes, fmt):
        piece = notes[start:end]
        if not href:
            out.append(piece)
            pos += len(piece)
            continue
        target = normalize_link(href)
        icon = link_icon(target)
        if piece == icon:
            out.append(piece)
            runs.append((pos, pos + 1, href))
            pos += 1
            continue
        out.append(piece)
        out.append(icon)
        runs.append((pos + len(piece), pos + len(piece) + 1, target))
        pos += len(piece) + 1
        changed = True
    if not changed:
        return notes, fmt
    return "".join(out), dump_format(runs)
