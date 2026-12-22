import pytest

from ctod.common.model import notes_rich_text
from ctod.common.note_links import (
    LINK_ICON,
    LINK_NETWORK_ICON,
    browser_link_spans,
    dump_format,
    goto_url,
    is_network_address,
    link_icon,
    migrate_links,
    normalize_link,
    normalize_url,
    parse_format,
    segments,
)


def test_parse_format_reads_runs_and_ignores_malformed_ones():
    assert parse_format("") == []
    assert parse_format("not json") == []
    assert parse_format("{}") == []
    assert parse_format('[[0,3,"https://example.com"],[5,6,"content"]]') == [
        (0, 3, "https://example.com"), (5, 6, "content")]
    # Old runs saved while notes had text sizes: the size is ignored.
    assert parse_format('[[0,3,2,"https://example.com"]]') == [(0, 3, "https://example.com")]
    assert parse_format('[[1,1,"x"],[2,1,"y"],[0,2,3],["a",2,"x"],[0,2,""]]') == []


def test_dump_format_merges_adjacent_same_links():
    assert dump_format([]) == ""
    assert dump_format([(2, 4, "x"), (0, 2, "x")]) == '[[0,4,"x"]]'
    assert dump_format([(0, 2, "x"), (2, 4, "x"), (1, 3, "y"), (5, 5, "z")]) == \
        '[[0,2,"x"],[1,3,"y"],[2,4,"x"]]'


def test_segments_cuts_runs_to_the_text():
    assert segments("abc", [(1, 99, "x")]) == [(0, 1, ""), (1, 3, "x")]
    assert segments("abc", [(-5, 2, "x")]) == [(0, 2, "x"), (2, 3, "")]
    assert segments("abc", []) == [(0, 3, "")]
    assert segments("", []) == []


@pytest.mark.parametrize("text, expected", [
    ("example.com", "https://example.com"),
    ("example.com/path", "https://example.com/path"),
    ("  https://example.com  ", "https://example.com"),
    ("http://example.com", "http://example.com"),
    ("mailto:a@example.com", "mailto:a@example.com"),
    ("tel:123", "tel:123"),
    ("  ", ""),
])
def test_normalize_url_and_goto_url_add_https(text, expected):
    assert normalize_url(text) == expected
    assert goto_url(text) == expected


@pytest.mark.parametrize("text, expected", [
    ("https://example.com", True),
    ("http://example.com/path", True),
    ("www.example.com", True),
    ("example.com", True),
    ("example.com/path?q=1", True),
    ("my secret", False),
    ("", False),
    ("mailto:a@example.com", False),
    ("C:\\temp\\file", False),
])
def test_is_network_address(text, expected):
    assert is_network_address(text) is expected


def test_all_links_use_the_same_icon_and_target_is_trimmed():
    assert normalize_link("  https://example.com  ") == "https://example.com"
    assert normalize_link("  some content \n") == "some content"
    assert link_icon("https://example.com") == LINK_ICON
    assert link_icon("anything") == LINK_ICON
    assert LINK_ICON == "\U0001F517"


def test_migrate_links_turns_text_links_and_old_icons_into_icons():
    notes, fmt = migrate_links("hello world", '[[0,5,"https://example.com"]]')
    assert notes == "hello" + LINK_ICON + " world"
    assert fmt == '[[5,6,"https://example.com"]]'

    notes, fmt = migrate_links("secret", '[[0,6,"secret"]]')
    assert (notes, fmt) == ("secret" + LINK_ICON, '[[6,7,"secret"]]')

    # Several and adjacent runs.
    notes, fmt = migrate_links("ab", '[[0,1,"x"],[1,2,"y"]]')
    assert notes == "a" + LINK_ICON + "b" + LINK_ICON
    assert fmt == '[[1,2,"x"],[3,4,"y"]]'

    # The old network icon becomes the one link icon (same target).
    notes, fmt = migrate_links("a" + LINK_NETWORK_ICON, '[[1,2,"https://example.com"]]')
    assert (notes, fmt) == ("a" + LINK_ICON, '[[1,2,"https://example.com"]]')

    # Already converted: unchanged, and running again changes nothing.
    source = ("a" + LINK_ICON, '[[1,2,"https://example.com"]]')
    assert migrate_links(*source) == source
    assert migrate_links(*migrate_links("a" + LINK_ICON, source[1])) == source
    # No links: unchanged.
    assert migrate_links("plain", "") == ("plain", "")


def test_notes_rich_text_uses_link_icons_and_blue_unlined_links():
    rich = notes_rich_text("a" + LINK_ICON + " b", [], '[[1,2,"example.com"]]')
    assert ('<a href="example.com" style="color:#007AFF;text-decoration:none;">'
            + LINK_ICON + "</a>") in rich
    # Old text links are migrated in the rich text as well.
    migrated = notes_rich_text("old", [], '[[0,3,"https://example.com"]]')
    assert ('old<a href="https://example.com" style="color:#007AFF;text-decoration:none;">'
            + LINK_ICON + "</a>") in migrated
    # Plain URLs, domains and IPs are linkified blue without underline.
    plain = notes_rich_text("see www.example.com and 192.168.1.5:8080/x")
    assert 'style="color:#007AFF;text-decoration:none;"' in plain
    assert '<a href="https://www.example.com"' in plain
    assert '<a href="https://192.168.1.5:8080/x"' in plain


def test_browser_link_spans_detect_urls_domains_ips_and_ports():
    text = "看 https://example.com/a?x=1. 和 www.example.com，example.org/p 以及 192.168.1.5:8080/x、localhost:3000"
    spans = browser_link_spans(text)
    assert [item[2] for item in spans] == [
        "https://example.com/a?x=1", "www.example.com", "example.org/p",
        "192.168.1.5:8080/x", "localhost:3000"]
    assert browser_link_spans("foo@example.com 999.1.1.1 hello world") == []
    assert is_network_address("192.168.1.5:8080/x")
    assert is_network_address("localhost:3000")
    assert not is_network_address("hello world")
