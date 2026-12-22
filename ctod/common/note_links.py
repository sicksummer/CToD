"""Notes link runs and link helpers (no Qt, usable by the repository and the editors).

Links on the notes text are kept apart from it as JSON runs [start, end, href] over the notes
text (Python string indices). Runs saved while notes had text sizes [start, end, size, href] still
load; their size is ignored.

Every link is shown as the same link icon (LINK_ICON, 🔗); the icon alone carries the target
text or address. Earlier versions used a separate network icon (LINK_NETWORK_ICON, 🛜) for
network addresses; migrate_links converts those icons to LINK_ICON.
"""

import json
import re
from typing import Iterable, List, Sequence, Tuple, Union

# Icons of links inserted at the notes cursor and the old network-only icon.
LINK_ICON = "\U0001F517"
LINK_COPY_ICON = LINK_ICON
LINK_NETWORK_ICON = "\U0001F6DC"
_NETWORK_PREFIX_RE = re.compile(r"^(?:https?://|www\.)", re.IGNORECASE)
_DOMAIN_RE = re.compile(
    r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
    r"(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+"
    r"(?::\d{1,5})?(?:[/?#]\S*)?$"
)
_URL_CHARS = r"A-Za-z0-9\-._~:/?#\[\]@!$&'()*+,;=%"
_SCHEME_URL_RE = re.compile(r"(?<![A-Za-z0-9_])https?://[" + _URL_CHARS + r"]+", re.IGNORECASE)
_BARE_ADDRESS_RE = re.compile(
    r"(?<![A-Za-z0-9_%+\-@])"
    r"(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
    r"(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+"
    r"|localhost)"
    r"(?::\d{1,5})?"
    r"(?:[/?#][" + _URL_CHARS + r"]*)?",
    re.IGNORECASE,
)
_TRAILING_URL_PUNCTUATION = ".,;:!?)]}'\""


def _valid_bare_host(host: str) -> bool:
    host = (host or "").strip()
    if not host:
        return False
    if host.lower() == "localhost":
        return True
    parts = host.split(".")
    if len(parts) == 4 and all(part.isdigit() for part in parts):
        return all(0 <= int(part) <= 255 for part in parts)
    if len(parts) < 2:
        return False
    tld = parts[-1]
    if not (re.fullmatch(r"[A-Za-z]{2,63}", tld)
            or re.fullmatch(r"xn--[A-Za-z0-9-]{2,59}", tld, re.IGNORECASE)):
        return False
    for label in parts[:-1]:
        if not re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?", label):
            return False
    return True


def _valid_bare_address(candidate: str) -> bool:
    host_part = re.split(r"[/?#]", candidate, maxsplit=1)[0]
    if host_part.startswith("["):
        return False
    if ":" in host_part:
        host, port = host_part.rsplit(":", 1)
        if not port.isdigit() or not (0 < int(port) <= 65535):
            return False
    else:
        host = host_part
    return _valid_bare_host(host)


def browser_link_spans(text: str) -> List[Tuple[int, int, str]]:
    """Spans (start, end, address) of browser-openable addresses in plain text: http(s) URLs,
    www / domain names, localhost and IPv4 addresses (with optional port/path)."""
    text = text or ""
    found: List[Tuple[int, int, str]] = []
    occupied: List[Tuple[int, int]] = []

    def overlaps(start: int, end: int) -> bool:
        return any(start < b and end > a for a, b in occupied)

    for match in _SCHEME_URL_RE.finditer(text):
        raw = match.group(0)
        while raw and raw[-1] in _TRAILING_URL_PUNCTUATION:
            raw = raw[:-1]
        if not raw or raw.lower() in ("http://", "https://"):
            continue
        after_scheme = raw.split("://", 1)[1]
        if not after_scheme or after_scheme.startswith(("/", "?")):
            continue
        end = match.start() + len(raw)
        found.append((match.start(), end, raw))
        occupied.append((match.start(), end))

    for match in _BARE_ADDRESS_RE.finditer(text):
        raw = match.group(0)
        while raw and raw[-1] in _TRAILING_URL_PUNCTUATION:
            raw = raw[:-1]
        if not raw:
            continue
        end = match.start() + len(raw)
        if overlaps(match.start(), end):
            continue
        if not _valid_bare_address(raw):
            continue
        found.append((match.start(), end, raw))
        occupied.append((match.start(), end))

    found.sort(key=lambda item: (item[0], item[1]))
    return found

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


def goto_url(text: str) -> str:
    """The address tried when "Goto" is pressed: the text itself with https:// added when it
    has no scheme."""
    return normalize_url(text)


def is_network_address(text: str) -> bool:
    """Whether the whole text is a browser-openable address (http(s), www, domain, localhost or
    IPv4, optionally with port/path)."""
    text = (text or "").strip()
    if not text or any(ch.isspace() for ch in text):
        return False
    spans = browser_link_spans(text)
    return len(spans) == 1 and spans[0][0] == 0 and spans[0][1] == len(text)


def normalize_link(text: str) -> str:
    """The stored target of an inserted link: the text as typed (trimmed), whether it is an
    address or other content."""
    return (text or "").strip()


def link_icon(text: str = "") -> str:
    """Every link uses the same icon (🔗)."""
    return LINK_ICON


def migrate_links(notes: str, fmt: str) -> Tuple[str, str]:
    """Convert old text links into icon links (the linked text keeps its text and gets a 🔗 right
    after it, which alone carries the link), and replace old 🛜 icons with 🔗. Returns
    (notes, format), unchanged when nothing has to change."""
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
        if piece in (LINK_ICON, LINK_NETWORK_ICON):
            if piece != LINK_ICON:
                changed = True
            out.append(LINK_ICON)
            runs.append((pos, pos + 1, target))
            pos += 1
            if target != href:
                changed = True
            continue
        out.append(piece)
        out.append(LINK_ICON)
        runs.append((pos + len(piece), pos + len(piece) + 1, target))
        pos += len(piece) + 1
        changed = True
    if not changed:
        return notes, fmt
    return "".join(out), dump_format(runs)
