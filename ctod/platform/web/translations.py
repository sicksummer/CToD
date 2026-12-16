"""Web UI translations: existing QML .ts strings plus web-only messages."""

import json
import logging
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Dict

log = logging.getLogger(__name__)

SUPPORTED = ("zh_CN", "en")


def _load_ts(path: Path) -> Dict[str, str]:
    try:
        tree = ET.parse(str(path))
    except (OSError, ET.ParseError) as exc:
        log.warning("cannot read translations %s: %s", path, exc)
        return {}
    messages: Dict[str, str] = {}
    for message in tree.getroot().iter("message"):
        source = message.findtext("source")
        translation = message.find("translation")
        if not source or translation is None:
            continue
        if translation.get("type") in ("unfinished", "vanished", "obsolete"):
            continue
        text = translation.text
        if text:
            messages[source] = text
    return messages


def _load_web(path: Path) -> Dict[str, Dict[str, str]]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        log.warning("cannot read web translations %s: %s", path, exc)
        return {}
    if not isinstance(data, dict):
        return {}
    return {lang: value for lang, value in data.items() if isinstance(value, dict)}


def load_translations(web_dir: Path, ts_path: Path) -> Dict[str, Dict[str, str]]:
    zhs = _load_ts(ts_path)
    extra = _load_web(web_dir / "i18n-web.json")
    result: Dict[str, Dict[str, str]] = {}
    for lang in SUPPORTED:
        merged: Dict[str, str] = {}
        if lang == "zh_CN":
            merged.update(zhs)
        for source, text in (extra.get(lang) or {}).items():
            if isinstance(source, str) and isinstance(text, str) and text:
                merged[source] = text
        result[lang] = merged
    return result
