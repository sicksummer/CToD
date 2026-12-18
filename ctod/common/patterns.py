"""Reusable fixed texts ("patterns") for the notes editor."""

import json
from typing import List, Tuple

from PySide6.QtCore import Property, QObject, QSettings, Signal, Slot

SETTINGS_KEY = "notes/patterns"
MAX_PATTERNS = 200
MAX_PATTERN_LENGTH = 20000


def normalize_pattern(text: str) -> str:
    if not isinstance(text, str):
        raise ValueError("pattern text must be a string")
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    if not text.strip():
        raise ValueError("pattern text must not be empty")
    if len(text) > MAX_PATTERN_LENGTH:
        raise ValueError("pattern text is too long")
    return text


def dedupe_patterns(patterns: List[str]) -> List[str]:
    """Keep the first occurrence of each pattern, in order."""
    seen = set()
    result: List[str] = []
    for item in patterns:
        if item not in seen:
            seen.add(item)
            result.append(item)
    return result


def normalize_patterns(patterns) -> List[str]:
    if not isinstance(patterns, (list, tuple)):
        raise ValueError("patterns must be a list")
    result = dedupe_patterns([normalize_pattern(item) for item in patterns])
    if len(result) > MAX_PATTERNS:
        raise ValueError("too many patterns")
    return result


def merge_synced_patterns(local, server, base) -> Tuple[List[str], bool]:
    """Three-way merge of local and account patterns; returns (patterns, needs_upload)."""
    local_patterns = normalize_patterns(local)
    server_patterns = normalize_patterns(server)
    base_patterns = normalize_patterns(base)
    if local_patterns == base_patterns:
        return server_patterns, False
    if server_patterns == base_patterns:
        return local_patterns, local_patterns != server_patterns
    merged = dedupe_patterns(local_patterns + server_patterns)
    if len(merged) > MAX_PATTERNS:
        raise ValueError("too many patterns")
    return merged, merged != server_patterns


def load_patterns(settings: QSettings) -> List[str]:
    raw = settings.value(SETTINGS_KEY, "", type=str)
    if not raw:
        return []
    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        return []
    if not isinstance(data, list):
        return []
    result: List[str] = []
    for item in data:
        try:
            result.append(normalize_pattern(item))
        except ValueError:
            continue
    return dedupe_patterns(result)[:MAX_PATTERNS]


def save_patterns(settings: QSettings, patterns: List[str]) -> None:
    settings.setValue(SETTINGS_KEY, json.dumps(list(patterns), ensure_ascii=False))
    settings.sync()


class PatternStore(QObject):
    """Fixed texts shown by the notes toolbar's pattern button, kept in QSettings."""

    changed = Signal()

    def __init__(self, settings: QSettings, parent=None):
        super().__init__(parent)
        self._settings = settings
        self._patterns = load_patterns(settings)

    def _get_patterns(self):
        return list(self._patterns)

    patterns = Property("QVariantList", _get_patterns, notify=changed)

    def _save(self, patterns: List[str]) -> None:
        normalized = normalize_patterns(patterns)
        if normalized == self._patterns:
            return
        self._patterns = normalized
        save_patterns(self._settings, self._patterns)
        self.changed.emit()

    def replace_patterns(self, patterns) -> None:
        """Replace the list with one from the account sync (deduplicated, no change signal when equal)."""
        self._save(patterns)

    @Slot(str, result=bool)
    def addPattern(self, text: str) -> bool:
        try:
            normalized = normalize_pattern(text)
        except ValueError:
            return False
        if len(self._patterns) >= MAX_PATTERNS:
            return False
        self._save(self._patterns + [normalized])
        return True

    @Slot(int, str, result=bool)
    def updatePattern(self, index: int, text: str) -> bool:
        if not 0 <= index < len(self._patterns):
            return False
        try:
            normalized = normalize_pattern(text)
        except ValueError:
            return False
        patterns = list(self._patterns)
        patterns[index] = normalized
        self._save(patterns)
        return True

    @Slot(int, result=bool)
    def removePattern(self, index: int) -> bool:
        if not 0 <= index < len(self._patterns):
            return False
        patterns = list(self._patterns)
        del patterns[index]
        self._save(patterns)
        return True
