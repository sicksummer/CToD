"""Browser unit tests for the Web front-end ES modules (real Edge/Chrome via CDP)."""

import json
import socket
import sys
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
WEB = REPO / "web"
UI_TESTS = REPO / "tests" / "ui"
if str(UI_TESTS) not in sys.path:
    sys.path.insert(0, str(UI_TESTS))

from web_cdp import CDP  # noqa: E402


class BlankHandler(SimpleHTTPRequestHandler):
    def do_GET(self):
        if self.path in ("/", "/blank"):
            body = b"<!doctype html><html><head><meta charset='utf-8'></head><body></body></html>"
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        super().do_GET()

    def log_message(self, *args):
        pass


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@pytest.fixture(scope="module")
def js_page(tmp_path_factory):
    handler = partial(BlankHandler, directory=str(WEB))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        cdp = CDP(port=free_port(), profile=str(tmp_path_factory.mktemp("edge-js")),
                  width=420, height=760)
    except RuntimeError as exc:
        server.shutdown()
        server.server_close()
        pytest.skip(str(exc))
    cdp.navigate("http://127.0.0.1:%d/blank" % port)
    try:
        yield cdp
    finally:
        cdp.close()
        server.shutdown()
        server.server_close()


def test_store_sync_summary_and_refresh_fetch_settings(js_page):
    summary = js_page.eval("""(async () => {
      const { Store } = await import('/js/store.js');
      const store = new Store();
      const todo = (id, uuid, title, extra = {}) => ({ id, uuid, title, ...extra });
      const oldTodos = [todo(1, 'u1', 'A')];
      const moved = todo(2, 'u2', 'B');
      // Server moved B to the trash and added C: trash change from the server, not a delete.
      const newTodos = [todo(1, 'u1', 'A'), todo(3, 'u3', 'C')];
      const trashMoved = store._syncSummary(oldTodos, newTodos, [1], {
        oldTrash: [], newTrash: [moved],
        oldPatterns: [], newPatterns: [],
        oldAmap: { amapKey: '', amapSecret: '' }, newAmap: { amapKey: '', amapSecret: '' },
      });
      // An event already in the trash changed on the server.
      const trashChanged = store._syncSummary([todo(1, 'u1', 'A')], [todo(1, 'u1', 'A')], [1], {
        oldTrash: [todo(2, 'u2', 'B')], newTrash: [todo(2, 'u2', 'B changed')],
        oldPatterns: [], newPatterns: [],
        oldAmap: { amapKey: '', amapSecret: '' }, newAmap: { amapKey: '', amapSecret: '' },
      });
      const patternsAdded = store._syncSummary([], [], [], {
        oldPatterns: ['a'], newPatterns: ['a', 'b', 'c'],
        oldAmap: { amapKey: '', amapSecret: '' }, newAmap: { amapKey: '', amapSecret: '' },
      });
      const patternsRemoved = store._syncSummary([], [], [], {
        oldPatterns: ['a', 'b'], newPatterns: ['a'],
        oldAmap: { amapKey: '', amapSecret: '' }, newAmap: { amapKey: '', amapSecret: '' },
      });
      const patternsReordered = store._syncSummary([], [], [], {
        oldPatterns: ['a', 'b'], newPatterns: ['b', 'a'],
        oldAmap: { amapKey: '', amapSecret: '' }, newAmap: { amapKey: '', amapSecret: '' },
      });
      const amapKeyChanged = store._syncSummary([], [], [], {
        oldAmap: { amapKey: 'old', amapSecret: 's1' },
        newAmap: { amapKey: 'new', amapSecret: 's1' },
      });
      const amapSecretChanged = store._syncSummary([], [], [], {
        oldAmap: { amapKey: 'old', amapSecret: 's1' },
        newAmap: { amapKey: 'old', amapSecret: 's2' },
      });
      const amapSame = store._syncSummary([], [], [], {
        oldAmap: { amapKey: 'old', amapSecret: 's1' },
        newAmap: { amapKey: 'old', amapSecret: 's1' },
      });
      return { trashMoved, trashChanged, patternsAdded, patternsRemoved, patternsReordered,
               amapKeyChanged, amapSecretChanged, amapSame };
    })()""")
    assert summary["trashMoved"]["trashFromServer"] == 1
    assert summary["trashMoved"]["deletedServerToLocal"] == 0
    assert summary["trashMoved"]["newFromServer"] == 1
    assert summary["trashMoved"]["trashToServer"] == 0
    assert summary["trashChanged"]["trashFromServer"] == 1
    assert summary["patternsAdded"]["patternsFromServer"] == 2
    assert summary["patternsRemoved"]["patternsFromServer"] == 1
    assert summary["patternsReordered"]["patternsFromServer"] == 1
    for key in ("patternsAdded", "patternsRemoved", "patternsReordered"):
        assert summary[key]["patternsToServer"] == 0
    assert summary["amapKeyChanged"]["amapFromServer"] == 1
    assert summary["amapSecretChanged"]["amapFromServer"] == 1
    assert summary["amapSame"]["amapFromServer"] == 0
    assert summary["amapKeyChanged"]["amapToServer"] == 0

    refreshed = js_page.eval("""(async () => {
      const { Store } = await import('/js/store.js');
      const store = new Store();
      const todo = (id, uuid, title, hash) => ({
        id, uuid, title, hash, notes: '', notesFormat: '', notesRich: '', notesSnippet: '',
        dueDate: '2026-12-23', dueTime: '', urgent: false, repeat: false, repeatUnit: 'day',
        repeatEvery: 1, repeatAt: '', location: '', images: [], achievable: true, plain: false,
        hasNotes: false, hasModified: false, done: false, doneAt: '', reopenedAt: '', carried: false,
        createdAt: '2026-12-23 10:00', modifiedAt: '', sortIndex: id, delayTimes: 0,
        deletedAt: null, lastAlarm: '', expanded: false, conflict: false,
      });
      store.applyBootstrap({
        user: { username: 'alice' },
        settings: { calendarShown: true, showCompleted: true, amapKey: 'old-key',
                    amapSecret: 'old-secret' },
        appInfo: { version: '1.0' },
        todos: [todo(1, 'u1', 'A', 'h1')],
        trash: [],
        patterns: ['base'],
        revision: 1,
        today: '2026-12-23',
        serverNow: '2026-12-23 12:00:00',
        amapEnabled: true,
      });
      const calls = [];
      const payloads = {
        '/api/v1/todos': { todos: [todo(1, 'u1', 'A', 'h1'), todo(4, 'u4', 'D', 'h4')],
                           revision: 2, today: '2026-12-23', serverNow: '2026-12-23 12:01:00' },
        '/api/v1/trash': { trash: [todo(5, 'u5', 'Deleted', 'h5')] },
        '/api/v1/patterns': { patterns: ['base', 'server1', 'server2'] },
        '/api/v1/settings': { settings: { calendarShown: true, showCompleted: true,
                                          amapKey: 'server-key', amapSecret: 'server-secret' },
                              amapEnabled: true },
      };
      window.fetch = async (url) => {
        calls.push(String(url));
        return { ok: true, status: 200, statusText: 'OK',
                 text: async () => JSON.stringify(payloads[String(url)]) };
      };
      await store.refresh();
      return {
        calls: calls.sort(),
        summary: store.lastSyncResult,
        trash: store.state.trash.length,
        patterns: store.state.patterns,
        amapKey: store.state.settings.amapKey,
        amapSecret: store.state.settings.amapSecret,
        todos: store.state.todos.map(item => item.title),
        localChanges: store.hasLocalChanges,
      };
    })()""")
    assert refreshed["calls"] == [
        "/api/v1/patterns", "/api/v1/settings", "/api/v1/todos", "/api/v1/trash"]
    assert refreshed["summary"]["newFromServer"] == 1
    assert refreshed["summary"]["trashFromServer"] == 1
    assert refreshed["summary"]["patternsFromServer"] == 2
    assert refreshed["summary"]["amapFromServer"] == 1
    assert refreshed["trash"] == 1
    assert refreshed["patterns"] == ["base", "server1", "server2"]
    assert refreshed["amapKey"] == "server-key" and refreshed["amapSecret"] == "server-secret"
    assert refreshed["todos"] == ["A", "D"]
    assert refreshed["localChanges"] is False


def test_search_js_highlighting_and_field_filters(js_page):
    result = js_page.eval("""(async () => {
      const { appendHighlighted, highlightMatches, searchTodos, makeSnippet, SEARCH_FIELDS } =
        await import('/js/search.js');
      const parent = document.createElement('div');
      appendHighlighted(parent, 'Needle <b> needle NEEDLE', 'needle');
      const marks = [...parent.querySelectorAll('mark.search-match')].map(m => m.textContent);
      const appended = {
        marks, text: parent.textContent, html: parent.innerHTML,
        bold: parent.querySelectorAll('b').length,
        markClass: parent.querySelector('mark').className,
      };
      const root = document.createElement('div');
      root.innerHTML = '<a href="/x">Needle</a> and <img src="/x.png"> needle';
      highlightMatches(root, 'needle');
      const walked = {
        marks: root.querySelectorAll('mark.search-match').length,
        link: root.querySelector('a') ? root.querySelector('a').getAttribute('href') : '',
        linkText: root.querySelector('a') ? root.querySelector('a').textContent : '',
        img: root.querySelectorAll('img').length,
      };
      const todos = [
        { id: 1, title: 'Alpha', notes: 'alpha note', location: '' },
        { id: 2, title: 'Beta', notes: '', location: 'Alpha road' },
        { id: 3, title: 'Gamma', notes: 'no', location: 'no' },
      ];
      const ids = items => items.map(item => item.todo.id);
      return {
        appended, walked, fields: SEARCH_FIELDS,
        all: ids(searchTodos(todos, 'alpha', SEARCH_FIELDS)),
        title: ids(searchTodos(todos, 'alpha', ['title'])),
        notes: ids(searchTodos(todos, 'alpha', ['notes'])),
        address: ids(searchTodos(todos, 'alpha', ['address'])),
        none: ids(searchTodos(todos, 'alpha', [])),
        blank: ids(searchTodos(todos, '   ', SEARCH_FIELDS)),
        snippet: makeSnippet('x'.repeat(40) + ' Needle ' + 'y'.repeat(40), 'needle'),
      };
    })()""")
    assert result["fields"] == ["title", "notes", "address"]
    assert result["appended"]["marks"] == ["Needle", "needle", "NEEDLE"]
    assert result["appended"]["text"] == "Needle <b> needle NEEDLE"
    assert result["appended"]["bold"] == 0 and "&lt;b&gt;" in result["appended"]["html"]
    assert result["appended"]["markClass"] == "search-match"
    assert result["walked"] == {"marks": 2, "link": "/x", "linkText": "Needle", "img": 1}
    assert result["all"] == [1, 2]
    assert result["title"] == [1]
    assert result["notes"] == [1]
    assert result["address"] == [2]
    assert result["none"] == [] and result["blank"] == []
    assert "…" in result["snippet"] and "Needle" in result["snippet"]


def test_main_view_shift_day_and_selected_date_label(js_page):
    result = js_page.eval("""(async () => {
      const { MainView } = await import('/js/main-view.js');
      const { store } = await import('/js/store.js');
      const root = document.createElement('div');
      root.className = 'main-root';
      document.body.appendChild(root);
      store.state = {
        user: { username: 'alice' }, settings: {}, todos: [], trash: [], patterns: [],
        revision: 0, connection: 'connected', today: '2026-12-31', selectedDate: '2026-12-31',
        showCompleted: true, calendarShown: false, amapEnabled: false,
      };
      const view = new MainView(root, { onOpenDetail() {}, onOpenTrash() {}, onLogout() {} });
      const snapshot = () => ({
        label: root.querySelector('.selected-date')?.textContent || '',
        todayDisabled: root.querySelector('.today-day')?.disabled,
        calendarDisplay: getComputedStyle(root.querySelector('.calendar-host')).display,
        previousDisabled: root.querySelector('.previous-day')?.disabled,
        nextDisabled: root.querySelector('.next-day')?.disabled,
      });
      view.renderDateView();
      const initial = snapshot();
      view._shiftDay(1);
      view.renderDateView();
      const next = snapshot();
      view._shiftDay(0);
      view.renderDateView();
      const today = snapshot();
      root.querySelector('.previous-day').click();
      view.renderDateView();
      const hiddenPrevious = snapshot();
      root.querySelector('.next-day').click();
      view.renderDateView();
      const hiddenNext = snapshot();
      root.querySelector('.today-day').click();
      view.renderDateView();
      const hiddenToday = snapshot();
      view.destroy();
      store.state = null;
      return { initial, next, today, hiddenPrevious, hiddenNext, hiddenToday };
    })()""")
    assert result["initial"] == {
        "label": "2026/12/31", "todayDisabled": True, "calendarDisplay": "none",
        "previousDisabled": False, "nextDisabled": False}
    assert result["next"]["label"] == "2027/01/01"
    assert result["next"]["todayDisabled"] is False
    assert result["today"]["label"] == "2026/12/31"
    assert result["today"]["todayDisabled"] is True
    assert result["hiddenPrevious"]["label"] == "2026/12/30"
    assert result["hiddenPrevious"]["calendarDisplay"] == "none"
    assert result["hiddenPrevious"]["todayDisabled"] is False
    assert result["hiddenNext"]["label"] == "2026/12/31"
    assert result["hiddenNext"]["todayDisabled"] is True
    assert result["hiddenToday"]["label"] == "2026/12/31"
    assert result["hiddenToday"]["todayDisabled"] is True
