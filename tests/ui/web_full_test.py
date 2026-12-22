"""Full browser UI test for the CToD web app (real Edge/Chrome over CDP, temporary data).

Usage: python tests/ui/web_full_test.py
Screenshots go to .pytest_cache/web_full_test/ (ignored by git). Exit code is 1 on any failure.
"""

import json
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from ctod.common.storage import TodoRepository
from ctod.platform.web.accounts import Accounts
from web_cdp import CDP

LINK = "\U0001F517"
BROWSER_LINKS = ["https://example.com", "www.example.org", "example.net",
                 "localhost:8080", "192.168.1.20:3000"]
PNG_B64 = ("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAF"
           "gwIAH0KF2QAAAABJRU5ErkJggg==")


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class WebUiTest:
    def __init__(self):
        self.checks = 0
        self.failures = []
        self.base = Path(tempfile.mkdtemp(prefix="ctod-web-ui-"))
        self.out = ROOT / ".pytest_cache" / "web_full_test"
        self.out.mkdir(parents=True, exist_ok=True)
        self.data_dir = self.base / "data"
        self.data_dir.mkdir()
        self.today = date.today()
        self.yesterday = self.today - timedelta(days=1)
        accounts = Accounts(self.data_dir)
        user = accounts.create_user("alice", "1")
        accounts.close()
        # The API marks a todo done on the current day, so seed a completed todo from an earlier
        # day directly to cover the locked-row behavior.
        self.user_id = int(user["id"])
        user_dir = self.data_dir / "users" / str(self.user_id)
        user_dir.mkdir(parents=True, exist_ok=True)
        repo = TodoRepository(str(user_dir / "todos.db"))
        locked = repo.add("Old Done", "old note", due_date=(self.today - timedelta(days=1)).isoformat())
        repo.set_done(locked.id, True, self.today - timedelta(days=1))
        repo.close()
        self.locked_id = locked.id
        self.port = free_port()
        self.server = subprocess.Popen(
            [sys.executable, str(ROOT / "web_server.py"), "--host", "127.0.0.1",
             "--port", str(self.port), "--data-dir", str(self.data_dir)],
            cwd=str(ROOT), stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT,
        )
        self.cdp = None

    def wait_server(self):
        for _ in range(120):
            try:
                urllib.request.urlopen("http://127.0.0.1:%d/api/v1/i18n/en" % self.port,
                                       timeout=1).read()
                return True
            except Exception:
                time.sleep(0.1)
        return False

    def check(self, name, condition, detail=""):
        self.checks += 1
        if condition:
            print("PASS", name, flush=True)
        else:
            text = name + (": " + str(detail) if detail != "" else "")
            print("FAIL", text, flush=True)
            self.failures.append(text)

    def run_step(self, name, func):
        try:
            func()
        except Exception as exc:  # noqa: BLE001
            self.checks += 1
            text = name + ": " + repr(exc)
            print("FAIL", text, flush=True)
            import traceback
            traceback.print_exc()
            self.failures.append(text)
            self.screenshot("FAIL-" + name.replace(" ", "_").replace("/", "_"))

    def screenshot(self, name):
        try:
            self.cdp.screenshot(str(self.out / (name + ".png")))
        except Exception:
            pass

    def js(self, expression):
        return self.cdp.eval(expression)

    def wait(self, expression, timeout=10.0):
        return self.cdp.wait_for(expression, timeout=timeout)

    def click(self, selector):
        result = self.js("""(() => {
          const el = document.querySelector(%s);
          if (!el) return false;
          el.click();
          return true;
        })()""" % json.dumps(selector))
        if not result:
            raise RuntimeError("element not found: " + selector)
        time.sleep(0.15)

    def click_button(self, root_selector, text):
        result = self.js("""(() => {
          const root = document.querySelector(%s) || document;
          const button = [...root.querySelectorAll('button')].find(
            b => b.textContent.trim() === %s);
          if (!button) return false;
          button.click();
          return true;
        })()""" % (json.dumps(root_selector), json.dumps(text)))
        if not result:
            raise RuntimeError("button %r not found in %s" % (text, root_selector))
        time.sleep(0.2)

    def set_value(self, selector, value):
        result = self.js("""(() => {
          const el = document.querySelector(%s);
          if (!el) return false;
          el.value = %s;
          el.dispatchEvent(new Event('input', {bubbles: true}));
          el.dispatchEvent(new Event('change', {bubbles: true}));
          return true;
        })()""" % (json.dumps(selector), json.dumps(value)))
        if not result:
            raise RuntimeError("input not found: " + selector)
        time.sleep(0.15)

    def fetch_api(self, method, path, body=None):
        options = {
            "method": method,
            "headers": {"X-Requested-With": "CToD", "Content-Type": "application/json"},
        }
        if body is not None:
            options["body"] = json.dumps(body)
        return self.js("""(async () => {
          const response = await fetch(%s, %s);
          let data = null;
          try { data = await response.json(); } catch (err) {}
          return {status: response.status, data};
        })()""" % (json.dumps(path), json.dumps(options)))

    def install_helpers(self):
        self.js("""(() => {
          window.__opened = [];
          window.open = (url) => {
            window.__opened.push(String(url || ""));
            return { close() {}, location: { set href(value) { window.__opened.push(String(value)); } } };
          };
          window.__copied = [];
          try {
            Object.defineProperty(navigator, "clipboard", {
              configurable: true,
              value: {
                writeText: async (text) => { window.__copied.push(String(text)); },
                write: async () => { window.__copied.push("[image]"); },
              },
            });
          } catch (err) {}
          try {
            const originalExec = document.execCommand ? document.execCommand.bind(document) : null;
            document.execCommand = (command, ...args) => {
              if (command === "copy") {
                const el = document.activeElement;
                if (el && typeof el.value === "string" && el.value) window.__copied.push(el.value);
                return true;
              }
              return originalExec ? originalExec(command, ...args) : false;
            };
          } catch (err) {}
          window.__clickNotesLink = (todoId, text) => {
            const host = document.querySelector(
              '.row-wrap[data-todo-id="' + todoId + '"] .notes-view');
            if (!host) return false;
            const link = [...host.querySelectorAll('a.notes-link')].find(a => a.textContent === text);
            if (!link) return false;
            link.click();
            return true;
          };
          window.__idForTitle = (title) => {
            const rows = [...document.querySelectorAll('.row-wrap')];
            const row = rows.find(r => {
              const el = r.querySelector('.row-title');
              return el && el.textContent === title;
            });
            return row ? row.dataset.todoId : null;
          };
          window.__rowForTitle = (title) => {
            const rows = [...document.querySelectorAll('.row-wrap')];
            return rows.find(r => {
              const el = r.querySelector('.row-title');
              return el && el.textContent === title;
            }) || null;
          };
          window.__clickText = (selector, text) => {
            const el = [...document.querySelectorAll(selector)].find(
              e => e.textContent.trim() === text);
            if (!el) return false;
            el.click();
            return true;
          };
          window.__key = (key, ctrl) => {
            document.dispatchEvent(new KeyboardEvent('keydown', {
              key, ctrlKey: Boolean(ctrl), bubbles: true, cancelable: true,
            }));
          };
          return true;
        })()""")

    def login(self):
        self.wait("document.querySelector('input[name=username]') !== null")
        self.set_value("input[name=username]", "alice")
        self.set_value("input[name=password]", "1")
        self.click("form.login-card button[type=submit]")
        self.wait("document.querySelector('.calendar .cal-cell.selected') !== null")

    def seed(self):
        today = self.today.isoformat()
        seeds = [
            {"title": "Alpha", "notes": "alpha notes", "dueDate": today},
            {"title": "Beta", "dueDate": today},
            {"title": "Gamma", "dueDate": today},
            {"title": "Done Today", "dueDate": today},
            {"title": "Office", "location": "Main Street 1", "dueDate": today},
            {"title": "Record", "notes": "record note", "dueDate": today, "achievable": False},
            {"title": "Links", "notes": " ".join(BROWSER_LINKS), "dueDate": today},
        ]
        ids = {"Old Done": self.locked_id}
        for seed in seeds:
            response = self.fetch_api("POST", "/api/v1/todos", seed)
            assert response["status"] == 200, response
            ids[seed["title"]] = response["data"]["id"]
        assert self.fetch_api("POST", "/api/v1/todos/%d/done" % ids["Done Today"],
                              {"done": True})["status"] == 200
        self.ids = ids

    def reload_app(self):
        self.cdp.navigate(self.url)
        self.wait("document.querySelector('.main-root .topbar') !== null")
        self.install_helpers()
        time.sleep(0.5)

    def get_todo(self, todo_id):
        data = self.fetch_api("GET", "/api/v1/todos")["data"]["todos"]
        return next(todo for todo in data if todo["id"] == todo_id)

    def pick_date(self, day):
        iso = day.isoformat() if hasattr(day, "isoformat") else str(day)
        selected = self.js("""(() => {
          const cell = document.querySelector('.cal-cell[data-date="%s"]');
          if (!cell) return false;
          const rect = cell.getBoundingClientRect();
          const opts = {bubbles: true, cancelable: true, pointerId: 5, pointerType: 'mouse',
                        button: 0, clientX: rect.left + rect.width / 2,
                        clientY: rect.top + rect.height / 2};
          cell.dispatchEvent(new PointerEvent('pointerdown', opts));
          cell.dispatchEvent(new PointerEvent('pointerup', opts));
          return true;
        })()""" % iso)
        if not selected:
            raise RuntimeError("calendar cell not found: " + iso)
        time.sleep(0.35)

    def press_escape(self):
        params = {"key": "Escape", "code": "Escape", "windowsVirtualKeyCode": 27,
                  "nativeVirtualKeyCode": 27}
        self.cdp.send("Input.dispatchKeyEvent", dict(params, type="keyDown"))
        self.cdp.send("Input.dispatchKeyEvent", dict(params, type="keyUp"))
        time.sleep(0.15)

    def open_trash_from_menu(self):
        self.click("button.more-button")
        self.wait("document.querySelector('.popover') !== null")
        self.js("window.__clickText('.popover .popover-item', 'Trash'); 1")
        self.wait("document.querySelector('.trash-page') !== null")

    def run(self):
        try:
            if not self.wait_server():
                raise RuntimeError("web server did not start")
            self.url = "http://127.0.0.1:%d/" % self.port
            cdp_port = free_port()
            self.cdp = CDP(port=cdp_port, profile=str(self.base / "edge"), width=420, height=760)
            try:
                self.cdp.send("Emulation.setLocaleOverride", {"locale": "zh-CN"})
            except Exception:
                pass
            self.cdp.set_viewport(420, 760, mobile=True, scale=2)
            self.cdp.navigate(self.url)
            self.phase_login()
            self.seed()
            self.reload_app()
            self.phase_calendar_and_settings()
            self.phase_rows_and_notes()
            self.phase_links_and_media()
            self.phase_lists()
            self.phase_locked_copy_trash()
            self.phase_drag_shortcuts_and_layout()
            self.phase_removed_and_logout()
            logs = [line for line in self.cdp.logs() if "EXCEPTION" in line]
            self.check("no uncaught JavaScript exceptions", not logs, logs)
        finally:
            self.screenshot("final")
            if self.cdp is not None:
                self.cdp.close()
            self.server.terminate()
            try:
                self.server.wait(timeout=5)
            except Exception:
                self.server.kill()
            shutil.rmtree(self.base, ignore_errors=True)
        print("WEB FULL TEST: %d passed, %d failed" % (
            self.checks - len(self.failures), len(self.failures)), flush=True)
        for failure in self.failures:
            print("  FAILED:", failure, flush=True)
        return 1 if self.failures else 0

    def phase_login(self):
        def login_checks():
            self.wait("document.querySelector('input[name=username]') !== null")
            self.check("web UI default language is English even for Chinese locale",
                       self.js("document.documentElement.lang") == "en"
                       and self.js("document.querySelector('.login-card button[type=submit]').textContent") == "Log in")
            self.check("login view has no language or test mode controls",
                       self.js("document.querySelector('.login-card select, .test-mode-tag') === null"))
            self.click("form.login-card button[type=submit]")
            self.wait("document.querySelector('.login-error').textContent.length > 0")
            self.check("empty login shows error",
                       self.js("document.querySelector('.login-error').textContent")
                       == "Enter the username and password")
            self.set_value("input[name=username]", "alice")
            self.set_value("input[name=password]", "wrong")
            self.click("form.login-card button[type=submit]")
            self.wait("document.querySelector('.login-error').textContent === 'Wrong username or password'")
            self.check("wrong password shows error", True)
            self.set_value("input[name=password]", "1")
            self.click("form.login-card button[type=submit]")
            self.wait("document.querySelector('.calendar .cal-cell.selected') !== null")
            self.check("one-character password logs in", True)
            self.install_helpers()
            self.screenshot("01-login-app")
        self.run_step("login screen", login_checks)

    def phase_calendar_and_settings(self):
        def calendar():
            state = self.js("""(() => {
              const cal = document.querySelector('.calendar');
              const sel = cal.querySelector('.cal-cell.selected');
              const circle = sel.querySelector('.cal-day-circle');
              const lunar = sel.querySelector('.cal-lunar');
              const c = circle.getBoundingClientRect();
              const l = lunar ? lunar.getBoundingClientRect() : null;
              const cs = getComputedStyle(circle);
              const ls = lunar ? getComputedStyle(lunar) : null;
              return {
                month: cal.querySelector('.cal-month').textContent,
                weekdays: [...cal.querySelectorAll('.cal-weekday')].map(x => x.textContent),
                weekRows: cal.querySelectorAll('.cal-week').length,
                bg: cs.backgroundColor,
                lunarColor: ls ? ls.color : '',
                lunarInside: l ? (l.y >= c.y && l.y + l.height <= c.y + c.height) : true,
                lunarText: lunar ? lunar.textContent : '',
                hasTestTag: document.querySelector('.test-mode-tag') !== null,
              };
            })()""")
            self.check("calendar selected day has blue background with lunar inside",
                       state["bg"] == "rgb(0, 122, 255)" and state["lunarInside"]
                       and state["lunarColor"] == "rgb(255, 255, 255)"
                       and bool(state["lunarText"]), state)
            self.check("calendar shows English month, Sunday first and week rows",
                       state["month"].split(" ")[0] in (
                           "January", "February", "March", "April", "May", "June", "July",
                           "August", "September", "October", "November", "December")
                       and state["weekdays"][0] == "Sun" and state["weekRows"] >= 5, state)
            self.check("no test mode tag in web UI", state["hasTestTag"] is False)
            self.screenshot("02-calendar")
        self.run_step("calendar", calendar)

        def hide_calendar_and_completed():
            self.click("button.calendar-toggle")
            self.wait("getComputedStyle(document.querySelector('.calendar-host')).display === 'none'")
            settings = self.fetch_api("GET", "/api/v1/settings")["data"]["settings"]
            self.check("hide calendar is saved on the server",
                       settings["calendarShown"] is False, settings)
            self.reload_app()
            self.check("hidden calendar survives reload",
                       self.js("getComputedStyle(document.querySelector('.calendar-host')).display") == "none")
            self.click("button.calendar-toggle")
            self.wait("getComputedStyle(document.querySelector('.calendar-host')).display !== 'none'")
            settings = self.fetch_api("GET", "/api/v1/settings")["data"]["settings"]
            self.check("show calendar is saved on the server", settings["calendarShown"] is True)

            self.click("button.completed-toggle")
            self.wait("document.querySelector('button.completed-toggle').classList.contains('active')")
            titles = self.js("[...document.querySelectorAll('.day-list .row-title')].map(x => x.textContent)")
            self.check("hide completed removes completed row",
                       "Done Today" not in titles and "Alpha" in titles, titles)
            settings = self.fetch_api("GET", "/api/v1/settings")["data"]["settings"]
            self.check("hide completed is saved on the server",
                       settings["showCompleted"] is False, settings)
            self.reload_app()
            titles = self.js("[...document.querySelectorAll('.day-list .row-title')].map(x => x.textContent)")
            self.check("hidden completed survives reload", "Done Today" not in titles, titles)
            self.click("button.completed-toggle")
            self.wait("!document.querySelector('button.completed-toggle').classList.contains('active')")
            titles = self.js("[...document.querySelectorAll('.day-list .row-title')].map(x => x.textContent)")
            self.check("show completed brings row back", "Done Today" in titles, titles)
        self.run_step("hide calendar and completed", hide_calendar_and_completed)

        def menu_content():
            self.click("button.more-button")
            self.wait("document.querySelector('.popover') !== null")
            items = self.js("[...document.querySelectorAll('.popover .popover-item')].map(x => x.textContent.trim())")
            self.check("main menu has expected entries and no removed features",
                       items == ["Trash", "AMap key\u2026", "Search\u2026", "About", "Log out"],
                       items)
            for gone in ("Language", "Follow system", "\u7b80\u4f53\u4e2d\u6587", "Import desktop data",
                         "Change password", "Test mode"):
                self.check("menu does not contain " + gone, gone not in items, items)
            self.js("window.__key('Escape', false); 1")
            time.sleep(0.25)
            self.click("button.more-button")
            self.wait("document.querySelector('.popover') !== null")
            self.js("window.__clickText('.popover .popover-item', 'About'); 1")
            self.wait("document.querySelector('.modal-backdrop') !== null")
            about = self.js("[...document.querySelectorAll('.about-line')].map(x => x.textContent)")
            self.check("about dialog shows version and author",
                       len(about) >= 2 and about[0].startswith("Version")
                       and about[1].startswith("Author:"), about)
            self.js("for (const line of document.querySelectorAll('.about-line')) for (let i = 0; i < 6; i++) line.click(); 1")
            time.sleep(0.2)
            self.check("tapping version does not enable test mode",
                       self.js("document.querySelector('.test-mode-tag') === null")
                       and "Test mode" not in self.js("document.querySelector('.modal-backdrop').textContent"))
            self.click_button(".modal-backdrop", "OK")
            time.sleep(0.2)
        self.run_step("main menu and about", menu_content)

    def phase_rows_and_notes(self):
        def expand_collapse():
            alpha_id = self.ids["Alpha"]
            self.check("task with notes expanded by default",
                       self.js("!!document.querySelector('.row-wrap[data-todo-id=\"%d\"] .notes-view')" % alpha_id)
                       and not self.js("!!document.querySelector('.row-wrap[data-todo-id=\"%d\"] .notes-indicator')" % alpha_id))
            gamma_id = self.ids["Gamma"]
            self.check("task without notes collapsed by default",
                       not self.js("!!document.querySelector('.row-wrap[data-todo-id=\"%d\"] .notes-view')" % gamma_id))
            self.click(".row-wrap[data-todo-id=\"%d\"] .row-title-line" % alpha_id)
            self.wait("!!document.querySelector('.row-wrap[data-todo-id=\"%d\"] .notes-indicator')" % alpha_id)
            self.check("clicking title line collapses row and shows indicator",
                       not self.js("!!document.querySelector('.row-wrap[data-todo-id=\"%d\"] .notes-view')" % alpha_id))
            stored = self.js("JSON.parse(localStorage.getItem('ctod.expanded') || '{}')")
            todo = self.get_todo(alpha_id)
            self.check("collapsed state is kept in the browser only",
                       stored.get(todo["uuid"]) is False and "expanded" not in todo,
                       (stored, todo))
            self.reload_app()
            self.check("collapsed state survives reload",
                       not self.js("!!document.querySelector('.row-wrap[data-todo-id=\"%d\"] .notes-view')" % alpha_id)
                       and self.js("!!document.querySelector('.row-wrap[data-todo-id=\"%d\"] .notes-indicator')" % alpha_id))
            self.click(".row-wrap[data-todo-id=\"%d\"] .row-title-line" % alpha_id)
            self.wait("!!document.querySelector('.row-wrap[data-todo-id=\"%d\"] .notes-view')" % alpha_id)
            self.click(".row-wrap[data-todo-id=\"%d\"] .notes-view" % alpha_id)
            time.sleep(0.3)
            self.check("clicking notes does not collapse row",
                       self.js("!!document.querySelector('.row-wrap[data-todo-id=\"%d\"] .notes-view')" % alpha_id))
        self.run_step("expand and collapse", expand_collapse)

        def detail_validation():
            alpha_id = self.ids["Alpha"]
            self.click(".row-wrap[data-todo-id=\"%d\"] .swipe-action.edit" % alpha_id)
            self.wait("document.querySelector('.detail-page') !== null")
            self.check("edit opens details page with title",
                       self.js("document.querySelector('.title-input').value") == "Alpha")
            self.set_value(".detail-page .title-input", "")
            self.check("empty title disables save",
                       self.js("document.querySelector('.detail-page .round-button.primary').disabled") is True)
            self.set_value(".detail-page .title-input", "Alpha edited")
            self.check("valid title enables save",
                       self.js("document.querySelector('.detail-page .round-button.primary').disabled") is False)
            self.click(".detail-page .round-button.primary")
            self.wait("document.querySelector('.detail-page') === null")
            todo = self.get_todo(alpha_id)
            self.check("edit saved immediately on server",
                       todo["title"] == "Alpha edited" and bool(todo["modifiedAt"]), todo)
            self.wait("document.querySelector('.save-status .save-status-text') !== null"
                      " && document.querySelector('.save-status .save-status-text').textContent === 'Saved'", 3)
            self.check("auto-save shows Saved beside the Sync button", True)
            self.ids["AlphaEdited"] = alpha_id

            # Cancel with changes asks to discard them.
            self.click(".row-wrap[data-todo-id=\"%d\"] .swipe-action.edit" % alpha_id)
            self.wait("document.querySelector('.detail-page') !== null")
            self.set_value(".detail-page .title-input", "Do not save")
            self.click(".detail-page .overlay-header .round-button:not(.primary)")
            self.wait("document.querySelector('.modal-backdrop') !== null")
            self.click_button(".modal-backdrop", "Discard")
            self.wait("document.querySelector('.detail-page') === null")
            todo = self.get_todo(alpha_id)
            self.check("discard cancels edits", todo["title"] == "Alpha edited", todo["title"])
        self.run_step("details and validation", detail_validation)

    def phase_links_and_media(self):
        alpha_id = self.ids["AlphaEdited"]
        links_id = self.ids["Links"]

        def link_toolbars_and_editor():
            self.click(".row-wrap[data-todo-id=\"%d\"] .swipe-action.edit" % alpha_id)
            self.wait("document.querySelector('.detail-page .notes-editor') !== null")
            toolbar = self.js("""(() => {
              const title = document.querySelector('.detail-page .title-toolbar');
              const notes = document.querySelector('.detail-page .notes-card .notes-toolbar');
              return {
                titleCount: title ? title.querySelectorAll('.notes-tool-button').length : -1,
                titlePattern: !!(title && title.querySelector('.pattern-tool-button')),
                notesCount: notes ? notes.querySelectorAll('.notes-tool-button').length : -1,
                notesPattern: !!(notes && notes.querySelector('.pattern-tool-button')),
                titleTitles: title ? [...title.querySelectorAll('.notes-tool-button')].map(b => b.title) : [],
                notesTitles: notes ? [...notes.querySelectorAll('.notes-tool-button')].map(b => b.title) : [],
              };
            })()""")
            self.check("title toolbar has patterns while notes toolbar has no pattern button",
                       toolbar["titleCount"] == 3 and toolbar["titlePattern"]
                       and toolbar["notesCount"] == 3 and not toolbar["notesPattern"]
                       and any("Patterns" in text for text in toolbar["titleTitles"])
                       and any("link" in text.lower() for text in toolbar["notesTitles"])
                       and not any("pattern" in text.lower() for text in toolbar["notesTitles"]),
                       toolbar)
            self.click(".detail-page .title-toolbar .pattern-tool-button")
            self.wait("document.querySelector('.pattern-popover') !== null")
            pattern_items = self.js(
                "[...document.querySelectorAll('.pattern-popover .popover-item')].map(x => x.textContent.trim())")
            self.check("title pattern button opens the pattern popover",
                       "Add" in pattern_items, pattern_items)
            self.js("window.__key('Escape', false); 1")
            self.wait("document.querySelector('.pattern-popover') === null")

            raw_text = " ".join(BROWSER_LINKS)
            self.js("""(() => {
              const ed = document.querySelector('.detail-page .notes-editor');
              ed.focus();
              document.execCommand('selectAll');
              document.execCommand('insertText', false, %s);
            })()""" % json.dumps(raw_text))
            self.wait("document.querySelectorAll('.detail-page .notes-editor .notes-auto-link').length === 5")
            auto_links = self.js("""(() => [...document.querySelectorAll(
                '.detail-page .notes-editor .notes-auto-link')].map(a => ({
                  text: a.textContent, href: a.dataset.href,
                  color: getComputedStyle(a).color,
                })))()""")
            self.check("editor shows raw browser addresses as blue auto links",
                       [item["text"] for item in auto_links] == BROWSER_LINKS
                       and all(item["href"] == item["text"] for item in auto_links)
                       and all(item["color"] == "rgb(0, 122, 255)" for item in auto_links),
                       auto_links)
            self.js("window.__opened = []; 1")
            self.js("""(() => {
              const a = [...document.querySelectorAll(
                '.detail-page .notes-editor .notes-auto-link')]
                .find(x => x.textContent === 'example.net');
              a.dispatchEvent(new MouseEvent('click', {
                bubbles: true, cancelable: true, ctrlKey: true,
              }));
            })()""")
            time.sleep(0.2)
            opened = self.js("window.__opened")
            self.check("Ctrl+click an editor auto link opens the browser directly",
                       "https://example.net" in opened
                       and self.js("document.querySelector('.link-copy-dialog, .link-dialog') === null"),
                       opened)

            self.js("""(() => {
              const ed = document.querySelector('.detail-page .notes-editor');
              ed.focus();
              document.execCommand('selectAll');
              document.execCommand('insertText', false, 'hello ');
            })()""")
            time.sleep(0.2)
            self.js("document.querySelectorAll('.detail-page .notes-card .notes-toolbar .notes-tool-button')[0].click(); 1")
            self.wait("document.querySelector('.link-dialog input') !== null")
            add_dialog = self.js("""(() => {
              const d = document.querySelector('.link-dialog');
              return {title: d.querySelector('.dialog-title')?.textContent || '',
                      buttons: [...d.querySelectorAll('.dialog-button')].map(b => b.textContent.trim()),
                      value: d.querySelector('input')?.value || ''};
            })()""")
            self.check("add-link dialog has an address field and Cancel / OK",
                       add_dialog["title"] == "Add link"
                       and add_dialog["buttons"] == ["Cancel", "OK"]
                       and add_dialog["value"] == "", add_dialog)
            self.set_value(".link-dialog input", "example.com")
            self.click(".link-dialog [data-action=ok]")
            self.wait("document.querySelector('.detail-page .notes-editor a.notes-link') !== null")
            editor = self.js("""(() => {
              const root = document.querySelector('.detail-page .notes-editor');
              const a = root.querySelector('a.notes-link');
              return {text: root.textContent, href: a ? a.dataset.href : null,
                      anchor: a ? a.textContent : null,
                      blue: a ? getComputedStyle(a).color : ''};
            })()""")
            self.check("notes link inserts a blue link icon with its href",
                       editor["text"] == "hello " + LINK and editor["href"] == "example.com"
                       and editor["anchor"] == LINK
                       and editor["blue"] == "rgb(0, 122, 255)", editor)

            self.js("""(() => {
              const ed = document.querySelector('.detail-page .notes-editor');
              ed.focus();
              const a = ed.querySelector('a.notes-link');
              const range = document.createRange();
              range.selectNodeContents(a);
              const sel = window.getSelection();
              sel.removeAllRanges();
              sel.addRange(range);
            })()""")
            time.sleep(0.1)
            self.js("document.querySelectorAll('.detail-page .notes-card .notes-toolbar .notes-tool-button')[0].click(); 1")
            self.wait("document.querySelector('.link-dialog input') !== null")
            edit_dialog = self.js("""(() => {
              const d = document.querySelector('.link-dialog');
              const input = d.querySelector('input');
              return {title: d.querySelector('.dialog-title')?.textContent || '',
                      buttons: [...d.querySelectorAll('.dialog-button')].map(b => b.textContent.trim()),
                      value: input ? input.value : '',
                      editable: !!(input && !input.disabled && !input.readOnly)};
            })()""")
            self.check("selected link opens the editable Edit link dialog with Copy / Save / Cancel",
                       edit_dialog["title"] == "Edit link"
                       and edit_dialog["buttons"] == ["Copy", "Save", "Cancel"]
                       and edit_dialog["value"] == "example.com"
                       and edit_dialog["editable"], edit_dialog)
            self.set_value(".link-dialog input", "example.org")
            self.click(".link-dialog [data-action=save]")
            self.wait("document.querySelector('.link-dialog') === null")
            edited = self.js("""(() => {
              const a = document.querySelector('.detail-page .notes-editor a.notes-link');
              return a ? {href: a.dataset.href, text: a.textContent} : null;
            })()""")
            self.check("Edit link saves the new address",
                       edited is not None and edited["href"] == "example.org"
                       and edited["text"] == LINK, edited)

            self.js("""(() => {
              const ed = document.querySelector('.detail-page .notes-editor');
              ed.focus();
              const a = ed.querySelector('a.notes-link');
              const range = document.createRange();
              range.selectNodeContents(a);
              const sel = window.getSelection();
              sel.removeAllRanges();
              sel.addRange(range);
            })()""")
            time.sleep(0.1)
            self.js("document.querySelectorAll('.detail-page .notes-card .notes-toolbar .notes-tool-button')[0].click(); 1")
            self.wait("document.querySelector('.link-dialog input') !== null")
            self.js("window.__copied = []; 1")
            self.click(".link-dialog [data-action=copy]")
            self.wait("window.__copied.includes('example.org')", 3)
            self.wait("document.querySelector('.link-dialog') === null")
            self.check("Edit link Copy copies the current address and closes",
                       "example.org" in self.js("window.__copied"))

            self.js("window.__opened = []; 1")
            self.js("""(() => {
              const a = document.querySelector('.detail-page .notes-editor a.notes-link');
              a.dispatchEvent(new MouseEvent('click', {
                bubbles: true, cancelable: true, ctrlKey: true,
              }));
            })()""")
            time.sleep(0.2)
            opened = self.js("window.__opened")
            self.check("Ctrl+click an editor link icon opens the browser directly",
                       "https://example.org" in opened
                       and self.js("document.querySelector('.link-copy-dialog, .link-dialog') === null"),
                       opened)

            # Number and icon buttons insert emoji at the cursor.
            self.js("""(() => {
              const ed = document.querySelector('.detail-page .notes-editor');
              ed.focus();
              const range = document.createRange();
              range.selectNodeContents(ed);
              range.collapse(false);
              const sel = window.getSelection();
              sel.removeAllRanges();
              sel.addRange(range);
            })()""")
            self.js("document.querySelectorAll('.detail-page .notes-card .notes-toolbar .notes-tool-button')[1].click(); 1")
            self.wait("document.querySelector('.emoji-popover') !== null")
            self.click(".emoji-popover .emoji-button")
            self.js("document.querySelectorAll('.detail-page .notes-card .notes-toolbar .notes-tool-button')[2].click(); 1")
            self.wait("document.querySelector('.emoji-popover') !== null")
            self.click(".emoji-popover .emoji-button")
            editor_text = self.js("document.querySelector('.detail-page .notes-editor').textContent")
            self.check("number and icon buttons insert emoji",
                       "\u0030\ufe0f\u20e3" in editor_text and "\U0001F4CC" in editor_text,
                       editor_text)

            self.js("""(() => {
              const input = document.querySelector('.detail-page .hidden-file-input');
              const binary = atob(%s);
              const bytes = new Uint8Array(binary.length);
              for (let i = 0; i < binary.length; i++) bytes[i] = binary.charCodeAt(i);
              const file = new File([bytes], 'dot.png', {type: 'image/png'});
              const transfer = new DataTransfer();
              transfer.items.add(file);
              input.files = transfer.files;
              input.dispatchEvent(new Event('change', {bubbles: true}));
            })()""" % json.dumps(PNG_B64))
            self.wait("document.querySelector('.detail-page .notes-editor img') !== null", 10)
            self.click(".detail-page .round-button.primary")
            self.wait("document.querySelector('.detail-page') === null")
        self.run_step("link toolbars and editor", link_toolbars_and_editor)

        def expanded_links_and_media():
            self.wait("document.querySelector('.row-wrap[data-todo-id=\"%d\"] .notes-view img') !== null" % alpha_id)
            self.check("uploaded image saved with the task", True)
            icon = self.js("""(() => {
              const row = document.querySelector('.row-wrap[data-todo-id="%d"]');
              const a = [...row.querySelectorAll('.notes-view a.notes-link')]
                .find(x => x.textContent === %s);
              return a ? {href: a.dataset.href, color: getComputedStyle(a).color} : null;
            })()""" % (alpha_id, json.dumps(LINK)))
            self.check("expanded notes show the link icon in blue with the saved href",
                       icon is not None and icon["href"] == "example.org"
                       and icon["color"] == "rgb(0, 122, 255)", icon)
            self.js("window.__opened = []; 1")
            self.js("window.__clickNotesLink(%d, %s); 1" % (alpha_id, json.dumps(LINK)))
            self.wait("document.querySelector('.link-copy-dialog') !== null")
            dialog = self.js("""(() => {
              const d = document.querySelector('.link-copy-dialog');
              return {title: d.querySelector('.dialog-title')?.textContent || '',
                      content: d.querySelector('.link-copy-content').textContent,
                      buttons: [...d.querySelectorAll('.dialog-button')].map(b => b.textContent.trim())};
            })()""")
            self.check("clicking the link icon opens the Link popup with Copy / Go / Cancel",
                       dialog["title"] == "Link" and dialog["content"] == "example.org"
                       and dialog["buttons"] == ["Copy", "Go", "Cancel"], dialog)
            self.click_button(".link-copy-dialog", "Go")
            time.sleep(0.25)
            self.check("Go opens the saved link address in the browser",
                       "https://example.org" in self.js("window.__opened")
                       and self.js("document.querySelector('.link-copy-dialog') === null"))
            self.js("window.__copied = []; 1")
            self.js("window.__clickNotesLink(%d, %s); 1" % (alpha_id, json.dumps(LINK)))
            self.wait("document.querySelector('.link-copy-dialog') !== null")
            self.click_button(".link-copy-dialog", "Copy")
            self.wait("window.__copied.includes('example.org')", 3)
            self.wait("document.querySelector('.link-copy-dialog') === null")
            self.check("Copy from the Link popup copies the content and closes", True)

            self.wait("!!document.querySelector('.row-wrap[data-todo-id=\"%d\"] .notes-view')" % links_id)
            note_links = self.js("""(() => {
              const row = document.querySelector('.row-wrap[data-todo-id="%d"]');
              return [...row.querySelectorAll('.notes-view a.notes-link')].map(a => ({
                text: a.textContent, href: a.dataset.href,
                color: getComputedStyle(a).color,
              }));
            })()""" % links_id)
            self.check("expanded notes show raw browser addresses as blue links",
                       [item["text"] for item in note_links] == BROWSER_LINKS
                       and all(item["href"] == item["text"] for item in note_links)
                       and all(item["color"] == "rgb(0, 122, 255)" for item in note_links),
                       note_links)
            for address in BROWSER_LINKS:
                expected = address if "://" in address else "https://" + address
                self.js("window.__opened = []; 1")
                clicked = self.js("window.__clickNotesLink(%d, %s)" % (links_id, json.dumps(address)))
                self.check("raw address link clickable: " + address, bool(clicked))
                self.wait("document.querySelector('.link-copy-dialog') !== null")
                raw_dialog = self.js("""(() => {
                  const d = document.querySelector('.link-copy-dialog');
                  return {content: d.querySelector('.link-copy-content').textContent,
                          buttons: [...d.querySelectorAll('.dialog-button')].map(b => b.textContent.trim())};
                })()""")
                self.check("raw address opens Link popup Copy / Go / Cancel: " + address,
                           raw_dialog["content"] == address
                           and raw_dialog["buttons"] == ["Copy", "Go", "Cancel"], raw_dialog)
                self.click_button(".link-copy-dialog", "Go")
                time.sleep(0.2)
                self.check("Go opens normalized raw address: " + address,
                           expected in self.js("window.__opened"))
            self.js("window.__copied = []; 1")
            self.js("window.__clickNotesLink(%d, %s); 1" % (links_id, json.dumps("example.net")))
            self.wait("document.querySelector('.link-copy-dialog') !== null")
            self.click_button(".link-copy-dialog", "Copy")
            self.wait("window.__copied.includes('example.net')", 3)
            self.wait("document.querySelector('.link-copy-dialog') === null")
            self.check("raw address Copy copies its text", True)

            self.click(".row-wrap[data-todo-id=\"%d\"] .notes-view img" % alpha_id)
            self.wait("document.querySelector('.image-viewer') !== null")
            self.check("clicking notes image opens viewer",
                       self.js("document.querySelector('.image-viewer-img') !== null"))
            self.js("""(() => {
              const stage = document.querySelector('.image-viewer-stage');
              stage.dispatchEvent(new MouseEvent('contextmenu', {bubbles: true, cancelable: true,
                clientX: 100, clientY: 100}));
            })()""")
            self.wait("document.querySelector('.image-viewer-menu') !== null")
            items = self.js("[...document.querySelectorAll('.image-viewer-menu .popover-item')].map(x => x.textContent.trim())")
            self.check("image viewer right click shows Copy", "Copy" in items, items)
            self.js("window.__clickText('.image-viewer-menu .popover-item', 'Copy'); 1")
            time.sleep(0.3)
            self.click(".image-viewer-close")
            self.wait("document.querySelector('.image-viewer') === null")
            self.check("image viewer closes", True)
        self.run_step("expanded notes links and image viewer", expanded_links_and_media)

    def phase_lists(self):
        def record_location_and_map():
            record = self.js("""(() => {
              const row = window.__rowForTitle('Record');
              const done = row ? row.querySelector('.row-done') : null;
              return {disabled: done ? done.disabled : null,
                      circle: !!(done && done.querySelector('.done-circle')),
                      svg: !!(done && done.querySelector('svg'))};
            })()""")
            self.check("record cannot be completed and shows a notebook icon",
                       record["disabled"] is True and not record["circle"] and record["svg"], record)
            office_id = self.ids["Office"]
            self.check("location task shows a status icon on the title line",
                       self.js("""(() => {
                         const row = document.querySelector('.row-wrap[data-todo-id="%d"]');
                         return !!(row && row.querySelector(
                           '.status-icons .status-icon[title="Main Street 1"]'));
                       })()""" % office_id))
            self.click(".row-wrap[data-todo-id=\"%d\"] .swipe-action.edit" % office_id)
            self.wait("document.querySelector('.detail-page .location-input') !== null")
            self.check("editing a location task shows its address",
                       self.js("document.querySelector('.detail-page .location-input').value") == "Main Street 1")
            self.js("window.__opened = []; 1")
            self.click(".detail-page .map-button")
            self.wait("document.querySelector('.map-picker') !== null")
            map_state = self.js("""(() => {
              const p = document.querySelector('.map-picker');
              return {title: p.querySelector('.overlay-title')?.textContent || '',
                      search: !!p.querySelector('.map-search-input'),
                      area: !!p.querySelector('.map-area')};
            })()""")
            self.check("map picker opens with a search bar and map area",
                       map_state["title"] == "Choose location" and map_state["search"]
                       and map_state["area"], map_state)
            self.click(".map-picker .map-open-button")
            time.sleep(0.6)
            opened = self.js("window.__opened.filter(x => x !== '')")
            self.check("map picker Open in Maps opens an AMap link",
                       any("amap.com" in url for url in opened), opened)
            self.click(".map-picker .overlay-header .round-button:not(.primary)")
            self.wait("document.querySelector('.map-picker') === null")
            self.click(".detail-page .overlay-header .round-button:not(.primary)")
            self.wait("document.querySelector('.detail-page') === null")
        self.run_step("records, locations and map", record_location_and_map)

        def create_task():
            self.click("button.fab")
            self.wait("document.querySelector('.detail-page') !== null")
            self.check("new task defaults to achievable", self.js("""(() => {
              const card = document.querySelector('.detail-page .type-card');
              const input = card ? card.querySelector('input[type=checkbox]') : null;
              return !!input && input.checked;
            })()"""))
            self.set_value(".detail-page .title-input", "New Task")
            self.click(".detail-page .round-button.primary")
            self.wait("document.querySelector('.detail-page') === null")
            self.wait("!!window.__rowForTitle('New Task')")
            new_id = int(self.js("window.__idForTitle('New Task')"))
            self.ids["New Task"] = new_id
            todo = self.get_todo(new_id)
            self.check("new task is created and saved", todo["title"] == "New Task", todo)
        self.run_step("create task", create_task)

        def search():
            self.click("button.more-button")
            self.wait("document.querySelector('.popover') !== null")
            self.js("window.__clickText('.popover .popover-item', 'Search\u2026'); 1")
            self.wait("document.querySelector('.search-page') !== null")
            self.check("search view opens from the main menu",
                       self.js("document.querySelector('.search-page .overlay-title').textContent") == "Search")
            self.set_value(".search-input", "record note")
            self.wait("document.querySelectorAll('.search-list .search-result').length === 1")
            result = self.js("""(() => {
              const row = document.querySelector('.search-list .search-result');
              return {title: row.querySelector('.search-result-title')?.textContent || '',
                      snippet: row.querySelector('.search-result-snippet')?.textContent || '',
                      history: row.querySelector('.search-result-history')?.textContent || ''};
            })()""")
            self.check("search matches notes and shows a snippet and history",
                       result["title"] == "Record" and "record note" in result["snippet"]
                       and result["history"].startswith("Created:"), result)
            self.set_value(".search-input", "no-such-event-xyz")
            self.wait("document.querySelector('.search-empty').style.display !== 'none'")
            self.check("search shows no matching events message",
                       self.js("document.querySelector('.search-empty').textContent") == "No matching events")
            self.set_value(".search-input", "Beta")
            self.wait("document.querySelector('.search-result-title')?.textContent === 'Beta'")
            self.click(".search-list .search-result")
            self.wait("document.querySelector('.search-page') === null && document.querySelector('.detail-page') !== null")
            self.check("clicking a search result opens its details",
                       self.js("document.querySelector('.detail-page .title-input').value") == "Beta")
            self.click(".detail-page .overlay-header .round-button:not(.primary)")
            self.wait("document.querySelector('.detail-page') === null")
        self.run_step("search", search)

    def phase_locked_copy_trash(self):
        def locked_copy():
            self.pick_date(self.yesterday)
            self.wait("!!window.__rowForTitle('Old Done')")
            self.check("old completed row is locked",
                       self.js("""(() => {
                         const row = window.__rowForTitle('Old Done');
                         const done = row.querySelector('.row-done');
                         return done && done.disabled;
                       })()"""))
            actions = self.js("""(() => {
              const row = window.__rowForTitle('Old Done');
              return [...row.querySelectorAll('.swipe-action')].map(x => x.textContent.trim());
            })()""")
            self.check("locked row swipe has View, Copy, Delete",
                       actions == ["View", "Copy", "Delete"], actions)
            self.click(".row-wrap[data-todo-id=\"%d\"] .swipe-action.copy" % self.ids["Old Done"])
            self.wait("document.querySelector('.copy-dialog') !== null")
            self.click(".copy-dialog [data-action=copy]")
            self.wait("document.querySelector('.copy-dialog') === null")
            time.sleep(0.4)
            self.pick_date(self.today)
            self.wait("!!window.__rowForTitle('Old Done')")
            self.check("locked todo copied to today",
                       self.js("[...document.querySelectorAll('.day-list .row-title')].filter(x => x.textContent === 'Old Done').length") >= 1)
        self.run_step("locked row copy", locked_copy)

        def swipe_delete_trash_restore():
            gamma_id = self.ids["Gamma"]
            self.pick_date(self.today)
            self.wait("!!window.__rowForTitle('Gamma')")
            # Swipe left with pointer events.
            self.js("""(() => {
              const row = window.__rowForTitle('Gamma');
              const card = row.querySelector('.row-card');
              const rect = card.getBoundingClientRect();
              const opts = {bubbles: true, cancelable: true, pointerId: 7, pointerType: 'mouse',
                            button: 0, clientX: rect.left + rect.width - 20, clientY: rect.top + 20};
              card.dispatchEvent(new PointerEvent('pointerdown', opts));
              window.dispatchEvent(new PointerEvent('pointermove', Object.assign({}, opts, {
                clientX: opts.clientX - 60})));
              window.dispatchEvent(new PointerEvent('pointermove', Object.assign({}, opts, {
                clientX: opts.clientX - 160})));
              window.dispatchEvent(new PointerEvent('pointerup', Object.assign({}, opts, {
                clientX: opts.clientX - 160})));
            })()""")
            time.sleep(0.5)
            self.check("left swipe opens row actions",
                       self.js("window.__rowForTitle('Gamma').classList.contains('swipe-open')"))
            self.click(".row-wrap[data-todo-id=\"%d\"] .swipe-action.delete" % gamma_id)
            self.wait("document.querySelector('.modal-backdrop') !== null")
            self.click_button(".modal-backdrop", "Delete")
            self.wait("!window.__rowForTitle('Gamma')")
            self.check("deleted row leaves date view", True)
            self.open_trash_from_menu()
            trash_titles = self.js("[...document.querySelectorAll('.trash-page .trash-title')].map(x => x.textContent)")
            self.check("trash page lists deleted task", "Gamma" in trash_titles, trash_titles)
            self.js("window.__clickText('.trash-title', 'Gamma'); 1")
            self.wait("document.querySelector('.popover') !== null")
            self.js("window.__clickText('.popover .popover-item', 'Restore to today'); 1")
            time.sleep(0.5)
            self.check("restore brings task back",
                       self.js("document.querySelectorAll('.trash-page .trash-row').length") == 0
                       and "Gamma" in self.js("[...document.querySelectorAll('.day-list .row-title')].map(x => x.textContent)"))
            self.click(".trash-page .overlay-header .round-button")
            self.wait("document.querySelector('.trash-page') === null")

            # Delete again, open trash and clear all.
            self.click(".row-wrap[data-todo-id=\"%d\"] .swipe-action.delete" % gamma_id)
            self.wait("document.querySelector('.modal-backdrop') !== null")
            self.click_button(".modal-backdrop", "Delete")
            self.wait("!window.__rowForTitle('Gamma')")
            self.open_trash_from_menu()
            self.click(".trash-page .trash-clear-button")
            self.wait("document.querySelector('.modal-backdrop') !== null")
            self.click_button(".modal-backdrop", "Delete")
            time.sleep(0.4)
            self.check("clear all empties trash",
                       self.js("document.querySelectorAll('.trash-page .trash-row').length") == 0)
            self.click(".trash-page .overlay-header .round-button")
            self.wait("document.querySelector('.trash-page') === null")
        self.run_step("swipe, trash and restore", swipe_delete_trash_restore)

    def phase_drag_shortcuts_and_layout(self):
        def drag_reorder():
            alpha_id = self.ids["AlphaEdited"]
            if self.js("!!document.querySelector('.row-wrap[data-todo-id=\"%d\"] .notes-view')" % alpha_id):
                self.click(".row-wrap[data-todo-id=\"%d\"] .row-title-line" % alpha_id)
                time.sleep(0.2)
            # Current order of today's tasks before the drag.
            before = self.js("[...document.querySelectorAll('.day-list .row-title')].map(x => x.textContent)")
            self.check("drag rows available including Beta and Office",
                       all(name in before for name in ("Beta", "Office")), before)
            self.check("Beta starts before Office", before.index("Beta") < before.index("Office"), before)
            self.js("""(async () => {
              const row = window.__rowForTitle('Beta');
              const card = row.querySelector('.row-card');
              const rect = card.getBoundingClientRect();
              const opts = {bubbles: true, cancelable: true, pointerId: 9, pointerType: 'mouse',
                            button: 0, clientX: rect.left + 80, clientY: rect.top + 20};
              card.dispatchEvent(new PointerEvent('pointerdown', opts));
              await new Promise(resolve => setTimeout(resolve, 650));
              for (const offset of [40, 100, 170, 240]) {
                window.dispatchEvent(new PointerEvent('pointermove', Object.assign({}, opts, {
                  clientY: opts.clientY + offset})));
                await new Promise(resolve => setTimeout(resolve, 50));
              }
              window.dispatchEvent(new PointerEvent('pointerup', Object.assign({}, opts, {
                clientY: opts.clientY + 240})));
            })()""")
            time.sleep(0.8)
            after = self.js("[...document.querySelectorAll('.day-list .row-title')].map(x => x.textContent)")
            self.check("long press drag changes the order", after != before, (before, after))
            server_order = self.js("""fetch('/api/v1/todos').then(r => r.json()).then(d =>
              d.todos.filter(t => !t.done).sort((a, b) => a.sortIndex - b.sortIndex || a.id - b.id)
                .map(t => t.title))""")
            self.check("dragged order saved on server",
                       server_order.index("Beta") > server_order.index("Office"), server_order)
        self.run_step("long press drag", drag_reorder)

        def sync_from_server():
            response = self.fetch_api("POST", "/api/v1/todos", {
                "title": "Synced", "dueDate": self.today.isoformat(),
            })
            self.check("external server change created", response["status"] == 200, response)
            self.click(".topbar-status")
            self.wait("!!window.__rowForTitle('Synced')", 10)
            self.check("Sync button pulls changes made on the server", True)
            self.wait("document.querySelector('.sync-result [data-key=newFromServer] .sync-result-count')?.textContent === '1'", 5)
            self.check("sync result shows one new event from server", True)
        self.run_step("manual sync from server", sync_from_server)

        def removed_shortcuts():
            self.js("document.body.click(); window.__key('a', true); 1")
            time.sleep(0.2)
            self.check("Ctrl+A no longer opens the removed address list",
                       self.js("document.querySelector('.address-view') === null")
                       and self.js("document.querySelectorAll('.trash-page').length") == 0)
            self.js("window.__key('d', true); 1")
            time.sleep(0.2)
            self.check("Ctrl+D no longer opens the removed diary list",
                       self.js("document.querySelector('.diary-view') === null"))
            self.js("window.__key('t', true); 1")
            self.js("window.__key('m', true); 1")
            self.js("window.__key('e', true); 1")
            time.sleep(0.25)
            self.check("Ctrl+T / Ctrl+M / Ctrl+E no longer open trash, view or edit",
                       self.js("document.querySelector('.trash-page') === null")
                       and self.js("document.querySelector('.detail-page') === null")
                       and self.js("document.querySelector('.date-view').style.display") != "none")

            self.click(".row-wrap[data-todo-id=\"%d\"] .swipe-action.edit" % self.ids["Beta"])
            self.wait("document.querySelector('.detail-page') !== null")
            self.click(".detail-page .overlay-header .round-button:not(.primary)")
            self.wait("document.querySelector('.detail-page') === null")
            self.check("Close returns from the details page", True)
        self.run_step("removed keyboard shortcuts and Escape", removed_shortcuts)

        def layout():
            self.cdp.set_viewport(1024, 800, mobile=False, scale=1)
            time.sleep(0.6)
            desktop = self.js("""(() => ({
              width: document.documentElement.scrollWidth, inner: window.innerWidth,
              calendar: !!document.querySelector('.calendar'),
              calendarWidth: document.querySelector('.calendar') ?
                document.querySelector('.calendar').getBoundingClientRect().width : 0,
            }))()""")
            self.check("desktop layout has no horizontal overflow and keeps a calendar",
                       desktop["width"] <= desktop["inner"] + 1
                       and desktop["calendar"] and desktop["calendarWidth"] < desktop["inner"],
                       desktop)
            self.screenshot("03-desktop-layout")
            self.cdp.set_viewport(360, 640, mobile=True, scale=2)
            time.sleep(0.6)
            narrow = self.js("""(() => ({
              width: document.documentElement.scrollWidth, inner: window.innerWidth,
              fab: !!document.querySelector('.fab') &&
                   getComputedStyle(document.querySelector('.fab')).display !== 'none',
            }))()""")
            self.check("narrow layout has no horizontal overflow and shows the add button",
                       narrow["width"] <= narrow["inner"] + 1 and narrow["fab"], narrow)
            self.screenshot("04-narrow-layout")
            self.cdp.set_viewport(420, 760, mobile=True, scale=2)
            time.sleep(0.4)
        self.run_step("desktop and narrow layout", layout)

    def phase_removed_and_logout(self):
        def removed_features():
            bootstrap = self.fetch_api("GET", "/api/v1/bootstrap")["data"]
            settings = self.fetch_api("GET", "/api/v1/settings")["data"]
            self.check("bootstrap and settings have no test mode or language",
                       "testMode" not in bootstrap and "language" not in bootstrap.get("settings", {})
                       and "testMode" not in settings and "language" not in settings.get("settings", {}))
            for method, path in (("POST", "/api/v1/test-mode"),
                                 ("POST", "/api/v1/import/desktop"),
                                 ("POST", "/api/v1/auth/password")):
                response = self.fetch_api(method, path, {})
                self.check("removed endpoint %s returns 404" % path,
                           response["status"] == 404, response["status"])
        self.run_step("removed web features", removed_features)

        def logout_login():
            self.click("button.more-button")
            self.wait("document.querySelector('.popover') !== null")
            self.js("window.__clickText('.popover .popover-item', 'Log out'); 1")
            self.wait("document.querySelector('form.login-card') !== null")
            self.check("log out returns to the login screen", True)
            self.js("""(() => {
              const token = document.cookie;
              return !/ctod_session=/.test(token);
            })()""")
            self.login()
            self.install_helpers()
            self.check("logging in again works",
                       self.js("document.querySelector('.calendar .cal-cell.selected') !== null"))
            self.screenshot("05-after-relogin")
        self.run_step("logout and login", logout_login)


def main():
    test = WebUiTest()
    return test.run()


if __name__ == "__main__":
    sys.exit(main())
