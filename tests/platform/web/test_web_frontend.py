"""Static checks on the web front end: fixed English UI, no removed features, expected assets."""

from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
WEB = REPO / "web"


def read_js(name):
    return (WEB / "js" / name).read_text(encoding="utf-8")


def test_frontend_language_is_fixed_to_english():
    i18n = read_js("i18n.js")
    assert 'const LANG = "en"' in i18n
    assert 'document.documentElement.lang = "en"' in i18n
    assert 'locale()' in i18n and '"en-US"' in i18n
    assert "localStorage" not in i18n and "navigator.language" not in i18n
    app = read_js("app.js")
    assert "loadLanguage()" in app
    assert "/i18n/zh_CN" not in app and "zh_CN" not in app


def test_frontend_has_no_removed_settings_or_actions():
    files = {path.name: path.read_text(encoding="utf-8") for path in (WEB / "js").glob("*.js")}
    for name, source in files.items():
        assert "testMode" not in source, name
        assert "test-mode" not in source, name
        assert "/api/v1/import/desktop" not in source, name
        assert "/api/v1/auth/password" not in source, name
    store = files["store.js"]
    for method in ("importDesktop", "changePassword", "setLanguage", "setTestMode"):
        assert method not in store
    main = files["main-view.js"]
    for removed in ("Import desktop data", "Change password", "Follow system", "简体中文"):
        assert removed not in main
    assert 't("Language")' not in main
    assert 't("Test mode")' not in main


def test_frontend_store_and_views_cover_current_features():
    store = read_js("store.js")
    for method in ("setExpanded", "moveTodo", "copyTodo", "deleteTodo", "restoreTodo",
                   "emptyTrash", "updateSettings", "setViewSetting", "uploadImage",
                   "saveTodo", "setDone", "getTodo", "resolveConflict", "findConflict",
                   "setPatterns", "addPattern", "updatePattern", "removePattern",
                   "lastDay", "showsOn", "dayTodos", "locked"):
        assert method in store, method
    for removed in ("diaryTodos", "addressTodos"):
        assert removed not in store, removed
    detail = read_js("detail-view.js")
    for text in ("link-dialog", "notes-tool-button", "hidden-file-input",
                 "date-section", "location-input", "Discard"):
        assert text in detail or text in read_js("dialog.js"), text
    notes = read_js("notes.js")
    assert "notes-link" in notes and "migrateLinks" in notes and "linkIcon" in notes
    image_viewer = read_js("image-viewer.js")
    assert "image-viewer-menu" in image_viewer and "copyViewerImage" in image_viewer
    calendar = read_js("calendar.js")
    assert "cal-day-circle" in calendar and "cal-lunar" in calendar
    css = (WEB / "css" / "app.css").read_text(encoding="utf-8")
    assert "notes-link" in css and "text-decoration: none" in css


def test_frontend_links_auto_detect_and_show_copy_go_dialog():
    notes = read_js("notes.js")
    editor = read_js("notes-editor.js")
    dialog = read_js("dialog.js")
    css = (WEB / "css" / "app.css").read_text(encoding="utf-8")
    # Raw browser addresses become blue links; Ctrl+click opens them in the editor.
    assert "browserLinkSpans" in notes and "appendLinkified" in notes
    assert "notes-auto-link" in editor and "notes-auto-link" in css
    assert "a.notes-link, .notes-auto-link" in editor
    assert "event.ctrlKey || event.metaKey" in editor
    # Clicking a link opens the Copy / Go / Cancel dialog.
    assert "showLinkCopyDialog" in dialog and "openNoteLink" in dialog
    assert 't("Copy")' in dialog and 't("Go")' in dialog and 't("Cancel")' in dialog
    assert "showGoto" in dialog and "window.open" in dialog
    main = read_js("main-view.js")
    detail = read_js("detail-view.js")
    assert "onLinkClick" in main and "openNoteLink" in main
    assert "onLinkClick" in detail and "openNoteLink" in detail


def test_frontend_link_editing_and_toolbar_patterns():
    detail = read_js("detail-view.js")
    notes = read_js("notes.js")
    # Existing links open an editable "Edit link" dialog with Copy / Save / Cancel.
    assert 't("Edit link")' in detail and 't("Add link")' in detail
    assert "onExisting" in detail and "insertLinkAt(offsets" in detail
    start = detail.index("const linkButton")
    on_existing = detail.index("if (onExisting)", start)
    edit_dialog = detail.index('t("Edit link")', on_existing)
    dialog_block = detail[on_existing:detail.index("return;", edit_dialog)]
    for label in ('t("Copy")', 't("Save")', 't("Cancel")'):
        assert label in dialog_block, label
    assert "urlInput" in dialog_block and "fmt.href" in detail[start:edit_dialog]
    # Pattern insertion is only on the title toolbar, not the notes toolbar.
    notes_toolbar = detail[detail.index("const notesToolbar"):detail.index("const toolbarSeparator")]
    assert "linkButton" in notes_toolbar and "numbersButton" in notes_toolbar
    assert "iconsButton" in notes_toolbar
    assert "pattern" not in notes_toolbar.lower()
    title_toolbar = detail[detail.index("const titleToolbar"):detail.index("const titleSeparator")]
    assert "titlePatternButton" in title_toolbar
    assert detail.count("pattern-tool-button") == 1
    assert "pattern-tool-button" in detail[:detail.index("const notesToolbar")]
    # Link icons remain in rendered notes.
    assert "LINK_ICON" in notes and "linkIcon" in notes


def test_web_translations_have_english_and_chinese_web_strings():
    import json
    data = json.loads((WEB / "i18n-web.json").read_text(encoding="utf-8"))
    assert set(data) >= {"en", "zh_CN"}
    for key in ("Log in", "Wrong username or password", "Enter the username and password",
                "Search", "Type to search", "No matching events",
                "%1 trash change synced to server", "%1 trash change synced from server",
                "%1 title pattern change synced to server",
                "%1 title pattern change synced from server",
                "%1 AMap key change synced to server", "%1 AMap key change synced from server"):
        assert data["en"][key] == key
        assert data["zh_CN"][key] != key
